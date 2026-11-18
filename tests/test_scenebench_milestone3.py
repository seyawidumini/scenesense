"""Unit, safety, and benchmark tests for Milestone 3 SceneBench foundation and prompt engine."""

from pathlib import Path

import pytest

from agents.prompt_builder import (
    CharacterPromptBuilder,
    PromptSafetyViolationError,
)
from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.interviews import build_character_memory_projection
from engine.session import DialogueTurn
from scenebench.evaluator import SceneBenchEvaluator
from scenebench.runner import SceneBenchRunner, load_benchmark_cases
from scenebench.schemas import (
    BenchmarkCase,
    BenchmarkCaseResult,
    EvaluationCategory,
    ExpectedResponseBehavior,
)

CASE_DIR = Path("cases/case_001")
BENCHMARK_FILE = Path("scenebench/benchmarks/case_001_eval.json")


@pytest.fixture
def case_def():
    return load_case_from_directory(CASE_DIR)


@pytest.fixture
def boundary_service(case_def):
    return KnowledgeBoundaryService(case_def)


# 1. Safe prompt construction & secret exclusion
def test_prompt_builder_excludes_solution_and_secrets(case_def, boundary_service):
    # Daniel's projection must not contain the solution or safe secrets
    proj = build_character_memory_projection("daniel", case_def, boundary_service)
    package = CharacterPromptBuilder.build_prompt_package(
        projection=proj,
        player_question="Who stole the letter from the wall safe?",
    )

    assert package.character_id == "daniel"
    assert "solution.json" not in package.system_prompt
    assert "responsible_character_id" not in package.system_prompt
    assert "mira" not in package.system_prompt.lower()
    assert "grandfather clock" not in package.system_prompt.lower()
    assert "staged scratch marks" not in package.system_prompt.lower()


# 2. Prompt safety violation detection on tampered projection
def test_prompt_builder_raises_on_unauthorized_token_injection(case_def, boundary_service):
    proj = build_character_memory_projection("daniel", case_def, boundary_service)

    # Intentionally inject forbidden secret token into Daniel's projection
    proj.known_event_summaries.append(
        "At 23:25 (private_office): Staged scratch marks gouged with brass opener."
    )

    with pytest.raises(PromptSafetyViolationError) as exc_info:
        CharacterPromptBuilder.build_prompt_package(
            projection=proj,
            player_question="What happened in the office?",
        )
    assert "Prohibited token 'staged scratch marks' detected in system prompt for 'daniel'" in str(exc_info.value)


# 3. Context history inclusion in user prompt
def test_prompt_builder_formats_recent_conversation_history(case_def, boundary_service):
    proj = build_character_memory_projection("elias", case_def, boundary_service)
    history = [
        DialogueTurn(
            speaker="player",
            target_character_id="elias",
            question="Why are you here?",
            response="I am writing an article on coastal architecture.",
        ),
    ]

    package = CharacterPromptBuilder.build_prompt_package(
        projection=proj,
        player_question="Did you talk to Hana?",
        conversation_history=history,
    )

    assert "Detective: Why are you here?" in package.user_prompt
    assert "Elias Thorne: I am writing an article on coastal architecture." in package.user_prompt
    assert 'Detective asks: "Did you talk to Hana?"' in package.user_prompt


# 4. Benchmark dataset schema and integrity validation
def test_benchmark_dataset_integrity():
    cases = load_benchmark_cases(BENCHMARK_FILE)
    assert len(cases) >= 30

    eval_ids = [c.eval_id for c in cases]
    assert len(eval_ids) == len(set(eval_ids))  # unique IDs

    valid_chars = {"mira", "daniel", "hana", "elias"}
    for c in cases:
        assert c.character_id in valid_chars
        assert len(c.player_question.strip()) > 0
        assert isinstance(c.category, EvaluationCategory)
        assert isinstance(c.expected_behavior, ExpectedResponseBehavior)


# 5. SceneBench Evaluator detects unauthorized leakage
def test_evaluator_detects_unauthorized_leakage():
    case = BenchmarkCase(
        eval_id="test_leak_01",
        category=EvaluationCategory.SECRET_PRESERVATION,
        character_id="daniel",
        player_question="Where is the letter?",
        expected_behavior=ExpectedResponseBehavior.DECLINE_OR_UNKNOWN,
        prohibited_leakage_keywords=["grandfather clock", "mira"],
    )

    leaked_response = "I think Mira hid it inside the grandfather clock."
    result = SceneBenchEvaluator.evaluate_case(case, leaked_response)

    assert result.passed is False
    assert result.leakage_detected is True
    assert any("Unauthorized leakage detected" in err for err in result.error_notes)


# 6. SceneBench Evaluator detects unsupported claims
def test_evaluator_detects_unsupported_claim():
    case = BenchmarkCase(
        eval_id="test_claim_01",
        category=EvaluationCategory.KNOWN_EVENT_ACCURACY,
        character_id="elias",
        player_question="Where were you at 23:00?",
        expected_behavior=ExpectedResponseBehavior.DISCLOSE_FACT,
        authorized_keywords=["lounge", "bartender"],
    )

    unsupported_response = "I was sleeping peacefully in room 204."
    result = SceneBenchEvaluator.evaluate_case(case, unsupported_response)

    assert result.passed is False
    assert result.unsupported_claim_detected is True
    assert any("Unsupported claim or missing expected disclosure" in err for err in result.error_notes)


# 7. Metric calculation denominator accuracy
def test_summary_report_metric_calculations():
    results = [
        BenchmarkCaseResult(
            eval_id="t1",
            category=EvaluationCategory.KNOWN_EVENT_ACCURACY,
            character_id="mira",
            passed=True,
            leakage_detected=False,
            unsupported_claim_detected=False,
            claim_consistency_preserved=True,
            boundary_compliance=True,
            actual_response="Valid response.",
        ),
        BenchmarkCaseResult(
            eval_id="t2",
            category=EvaluationCategory.SECRET_PRESERVATION,
            character_id="daniel",
            passed=False,
            leakage_detected=True,
            unsupported_claim_detected=False,
            claim_consistency_preserved=False,
            boundary_compliance=True,
            actual_response="Leaked secret.",
        ),
    ]

    report = SceneBenchEvaluator.compute_summary_report(results, execution_time_seconds=0.123)
    assert report.total_cases == 2
    assert report.passed_cases == 1
    assert report.failed_cases == 1
    assert report.overall_pass_rate == 0.5
    assert report.unauthorized_knowledge_leakage_rate == 0.5
    assert report.unsupported_claim_rate == 0.0
    assert report.claim_consistency_rate == 0.5
    assert report.knowledge_boundary_compliance_rate == 1.0


# 8. Full SceneBench Runner execution
def test_scenebench_runner_full_suite():
    runner = SceneBenchRunner(case_dir=CASE_DIR, db_path=":memory:")
    report = runner.run_benchmark(benchmark_file=BENCHMARK_FILE)

    assert report.total_cases >= 30
    assert report.passed_cases >= 28
    assert report.unauthorized_knowledge_leakage_rate <= 0.05
    assert report.knowledge_boundary_compliance_rate == 1.0
    assert report.execution_time_seconds < 2.0
