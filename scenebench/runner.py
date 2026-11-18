"""Benchmark test runner for SceneBench v0."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from agents.prompt_builder import CharacterPromptBuilder, PromptSafetyViolationError
from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.coordinator import MysteryEngine
from engine.interviews import build_character_memory_projection
from engine.store import SessionStore
from scenebench.evaluator import SceneBenchEvaluator
from scenebench.schemas import BenchmarkCase, BenchmarkSummaryReport


def load_benchmark_cases(json_path: str | Path) -> list[BenchmarkCase]:
    """Load benchmark evaluation cases from JSON file."""
    path = Path(json_path)
    if not path.exists():
        raise FileNotFoundError(f"Benchmark file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)

    return [BenchmarkCase.model_validate(item) for item in raw_data]


class SceneBenchRunner:
    """Orchestrates benchmark execution across test cases and produces reports."""

    def __init__(
        self,
        case_dir: str | Path = "cases/case_001",
        db_path: str | Path = ":memory:",
    ) -> None:
        self.case = load_case_from_directory(case_dir)
        self.boundary = KnowledgeBoundaryService(self.case)
        self.store = SessionStore(db_path)
        self.engine = MysteryEngine(case=self.case, boundary=self.boundary, store=self.store)

    def run_benchmark(
        self,
        benchmark_file: str | Path = "scenebench/benchmarks/case_001_eval.json",
        output_report_path: str | Path | None = None,
    ) -> BenchmarkSummaryReport:
        """Run all test cases in the benchmark file and return summary report."""
        cases = load_benchmark_cases(benchmark_file)
        results = []

        start_time = time.perf_counter()

        for case_item in cases:
            # 1. Start dedicated session for this evaluation case
            session = self.engine.start_session(self.case.metadata.case_id)

            # 2. Add confronted evidence to the session
            if case_item.confronted_evidence_ids:
                session.discovered_evidence_ids.extend(case_item.confronted_evidence_ids)
                self.store.save_session(session)

            # 3. Build character projection and test prompt safety
            projection = build_character_memory_projection(
                case_item.character_id, self.case, self.boundary
            )

            prompt_compliant = True
            try:
                confronted_titles = [
                    self.engine.evidence_by_id[eid].title
                    for eid in case_item.confronted_evidence_ids
                    if eid in self.engine.evidence_by_id
                ]
                CharacterPromptBuilder.build_prompt_package(
                    projection=projection,
                    player_question=case_item.player_question,
                    conversation_history=session.conversation_history,
                    confronted_evidence_titles=confronted_titles,
                )
            except PromptSafetyViolationError:
                prompt_compliant = False

            # 4. Generate mock character interview response
            turn = self.engine.interview_character(
                session_id=session.session_id,
                character_id=case_item.character_id,
                question=case_item.player_question,
            )

            # 5. Evaluate response against benchmark case criteria
            case_result = SceneBenchEvaluator.evaluate_case(
                case=case_item,
                actual_response=turn.response,
                prompt_boundary_compliant=prompt_compliant,
            )
            results.append(case_result)

        elapsed = time.perf_counter() - start_time
        report = SceneBenchEvaluator.compute_summary_report(results, execution_time_seconds=elapsed)

        if output_report_path:
            out_file = Path(output_report_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(report.model_dump_json(indent=2))

        return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SceneBench v0 evaluation framework.")
    parser.add_argument(
        "--benchmark",
        type=str,
        default="scenebench/benchmarks/case_001_eval.json",
        help="Path to benchmark JSON dataset.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="docs/scenebench_v0_report.json",
        help="Output path for evaluation JSON report.",
    )
    args = parser.parse_args()

    print(f"Running SceneBench on '{args.benchmark}'...")
    runner = SceneBenchRunner()
    report = runner.run_benchmark(args.benchmark, args.output)

    print("\n================ SceneBench v0 Summary ================")
    print(f"Total Cases: {report.total_cases}")
    print(f"Passed: {report.passed_cases} ({report.overall_pass_rate * 100:.1f}%)")
    print(f"Failed: {report.failed_cases}")
    print(f"Leakage Rate: {report.unauthorized_knowledge_leakage_rate * 100:.1f}%")
    print(f"Unsupported Claim Rate: {report.unsupported_claim_rate * 100:.1f}%")
    print(f"Claim Consistency Rate: {report.claim_consistency_rate * 100:.1f}%")
    print(f"Boundary Compliance: {report.knowledge_boundary_compliance_rate * 100:.1f}%")
    print(f"Execution Time: {report.execution_time_seconds:.3f}s")
    print(f"Saved machine-readable report to: {args.output}")
    print("=======================================================\n")


if __name__ == "__main__":
    main()
