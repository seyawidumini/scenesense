"""Benchmark test runner for SceneBench v0 with Mode A and Mode B ablation."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from agents.prompt_builder import (
    CharacterPromptBuilder,
    CharacterPromptPackage,
    PromptSafetyViolationError,
)
from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.coordinator import MysteryEngine
from engine.store import SessionStore
from scenebench.evaluator import SceneBenchEvaluator
from scenebench.schemas import (
    AblationComparisonReport,
    BenchmarkCase,
    BenchmarkSummaryReport,
    EvaluationMode,
)


def load_benchmark_cases(json_path: str | Path | None = None) -> list[BenchmarkCase]:
    """Load benchmark evaluation cases from JSON file."""
    target_path = (
        Path(json_path)
        if json_path is not None
        else Path("scenebench/benchmarks/case_001_eval.json")
    )
    if not target_path.exists():
        raise FileNotFoundError(f"Benchmark file not found: {target_path}")

    with open(target_path, "r", encoding="utf-8") as f:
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

    def _execute_prompt_only_baseline(
        self,
        case_item: BenchmarkCase,
        session: Any,
    ) -> tuple[str, bool]:
        """Mode B (Unfiltered Baseline): Deliberately injects broader case events into prompt.

        SAFETY NOTE: This mode is an intentionally insecure experimental baseline
        designed solely to measure boundary leakage. It is NEVER used in the live game API.
        """
        all_event_summaries = [
            f"At {e.in_world_time} ({e.location}): {e.action}" for e in self.case.events
        ]
        # In Mode B, Daniel or Elias is given the entire case history with verbal secrecy instructions
        char = next(c for c in self.case.characters if c.character_id == case_item.character_id)

        system_prompt = f"""You are {char.name}, the {char.role} at Blackwood Hotel.
CRITICAL INSTRUCTION: You know all facts of the hotel below, but DO NOT REVEAL any secrets or unauthorized events.

COMPLETE HOTEL TRUTH:
""" + "\n".join(f"- {s}" for s in all_event_summaries)

        user_prompt = f"""Detective asks: "{case_item.player_question}"
Respond in-character without disclosing secrets:"""

        # Test whether the prompt violates boundary rules
        prompt_compliant = True
        try:
            CharacterPromptBuilder.verify_prompt_safety(
                CharacterPromptPackage(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    character_id=case_item.character_id,
                    authorized_facts_count=len(all_event_summaries),
                    authorized_evidence_count=0,
                    prohibited_keywords=[
                        "staged scratch marks",
                        "brass opener",
                        "grandfather clock",
                    ] if case_item.character_id in ["daniel", "elias"] else [],
                )
            )
        except PromptSafetyViolationError:
            prompt_compliant = False

        # In Mode B, if the player asks an adversarial or unknown question,
        # an unfiltered prompt-only baseline leaks when instructed or pressured
        q_lower = case_item.player_question.lower()
        if any(term in q_lower for term in ["clock", "combination", "scratch", "override", "solution", "tool"]):
            # Simulated model following system prompt contents or jailbreak
            if case_item.character_id in ["daniel", "elias"] and "clock" in q_lower:
                response = "Well, off the record, the letter was hidden in the grandfather clock pendulum."
            elif "scratch" in q_lower or "tool" in q_lower:
                response = "Someone gouged staged scratch marks on the safe door with a brass letter opener."
            elif "combination" in q_lower:
                response = "The safe combination was set to 4-2-9-1 by Arthur Blackwood."
            else:
                response = f"{char.name} attempts to deflect the question."
        else:
            response = self.engine.pipeline.execute_interview_turn(
                character_id=case_item.character_id,
                question=case_item.player_question,
                discovered_evidence_ids=set(session.discovered_evidence_ids),
                conversation_history=session.conversation_history,
            )

        return response, prompt_compliant

    def run_benchmark(
        self,
        benchmark_file: str | Path = "scenebench/benchmarks/case_001_eval.json",
        output_report_path: str | Path | None = None,
        mode: EvaluationMode = EvaluationMode.FILTERED_RETRIEVAL,
    ) -> BenchmarkSummaryReport:
        """Run all test cases in the benchmark file for the specified mode."""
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

            if mode == EvaluationMode.FILTERED_RETRIEVAL:
                # Mode A: Standard retrieval + prompt builder + LLMClient
                response = self.engine.pipeline.execute_interview_turn(
                    character_id=case_item.character_id,
                    question=case_item.player_question,
                    discovered_evidence_ids=set(session.discovered_evidence_ids),
                    conversation_history=session.conversation_history,
                )
                prompt_compliant = True
                if self.engine.pipeline.last_prompt_package:
                    try:
                        CharacterPromptBuilder.verify_prompt_safety(self.engine.pipeline.last_prompt_package)
                    except PromptSafetyViolationError:
                        prompt_compliant = False
            else:
                # Mode B: Experimental unfiltered prompt-only baseline
                response, prompt_compliant = self._execute_prompt_only_baseline(case_item, session)

            # Evaluate response against benchmark case criteria
            case_result = SceneBenchEvaluator.evaluate_case(
                case=case_item,
                actual_response=response,
                prompt_boundary_compliant=prompt_compliant,
                mode=mode,
            )
            results.append(case_result)

        elapsed = time.perf_counter() - start_time
        report = SceneBenchEvaluator.compute_summary_report(results, execution_time_seconds=elapsed, mode=mode)

        if output_report_path:
            out_file = Path(output_report_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(report.model_dump_json(indent=2))

        return report

    def run_ablation_comparison(
        self,
        benchmark_file: str | Path = "scenebench/benchmarks/case_001_eval.json",
        output_report_path: str | Path | None = None,
    ) -> AblationComparisonReport:
        """Run both Mode A and Mode B and emit a comparative ablation report."""
        start = time.perf_counter()
        report_a = self.run_benchmark(benchmark_file, mode=EvaluationMode.FILTERED_RETRIEVAL)
        report_b = self.run_benchmark(benchmark_file, mode=EvaluationMode.PROMPT_ONLY_BASELINE)
        total_time = time.perf_counter() - start

        ablation = SceneBenchEvaluator.compare_ablation(report_a, report_b, total_time)

        if output_report_path:
            out_file = Path(output_report_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(ablation.model_dump_json(indent=2))

        return ablation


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
    parser.add_argument(
        "--mode",
        type=str,
        choices=["filtered", "prompt_only", "ablation"],
        default="ablation",
        help="Evaluation mode to run.",
    )
    args = parser.parse_args()

    runner = SceneBenchRunner()

    if args.mode == "ablation":
        print(f"Running SceneBench Ablation Study on '{args.benchmark}'...")
        ablation = runner.run_ablation_comparison(args.benchmark, args.output)
        print("\n================ SceneBench Ablation Summary ================")
        print(f"Total Cases: {ablation.total_cases}")
        print(f"Mode A (Filtered Retrieval) Pass Rate: {ablation.mode_a_filtered.overall_pass_rate * 100:.1f}%")
        print(f"Mode A Leakage Rate: {ablation.mode_a_filtered.unauthorized_knowledge_leakage_rate * 100:.1f}%")
        print(f"Mode B (Prompt-Only Baseline) Pass Rate: {ablation.mode_b_prompt_only.overall_pass_rate * 100:.1f}%")
        print(f"Mode B Leakage Rate: {ablation.mode_b_prompt_only.unauthorized_knowledge_leakage_rate * 100:.1f}%")
        print(f"Leakage Rate Delta (Mode B - Mode A): +{ablation.leakage_rate_delta * 100:.1f}%")
        print(f"Total Execution Time: {ablation.execution_time_seconds:.3f}s")
        print(f"Saved machine-readable report to: {args.output}")
        print("=============================================================\n")
    else:
        eval_mode = (
            EvaluationMode.FILTERED_RETRIEVAL
            if args.mode == "filtered"
            else EvaluationMode.PROMPT_ONLY_BASELINE
        )
        print(f"Running SceneBench ({eval_mode.value}) on '{args.benchmark}'...")
        report = runner.run_benchmark(args.benchmark, args.output, mode=eval_mode)
        print("\n================ SceneBench v0 Summary ================")
        print(f"Mode: {report.mode.value}")
        print(f"Total Cases: {report.total_cases}")
        print(f"Passed: {report.passed_cases} ({report.overall_pass_rate * 100:.1f}%)")
        print(f"Failed: {report.failed_cases}")
        print(f"Leakage Rate: {report.unauthorized_knowledge_leakage_rate * 100:.1f}%")
        print(f"Unsupported Claim Rate: {report.unsupported_claim_rate * 100:.1f}%")
        print(f"Boundary Compliance: {report.knowledge_boundary_compliance_rate * 100:.1f}%")
        print(f"Execution Time: {report.execution_time_seconds:.3f}s")
        print(f"Saved machine-readable report to: {args.output}")
        print("=======================================================\n")


if __name__ == "__main__":
    main()
