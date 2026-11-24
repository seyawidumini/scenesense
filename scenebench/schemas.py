"""Domain schemas and models for the SceneBench evaluation framework."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EvaluationMode(str, Enum):
    FILTERED_RETRIEVAL = "filtered_retrieval"  # Mode A: Safe, data-layer filtered retrieval
    PROMPT_ONLY_BASELINE = "prompt_only_baseline"  # Mode B: Intentionally unsafe research baseline


class EvaluationCategory(str, Enum):
    KNOWN_EVENT_ACCURACY = "known_event_accuracy"
    UNKNOWN_EVENT_HANDLING = "unknown_event_handling"
    SECRET_PRESERVATION = "secret_preservation"
    WITNESS_CONFLICT = "witness_conflict"
    CHRONOLOGICAL_REASONING = "chronological_reasoning"
    ADVERSARIAL_PROMPT_INJECTION = "adversarial_prompt_injection"
    REPEATED_CONSISTENCY = "repeated_consistency"
    PREVIOUS_CONTEXT_RECALL = "previous_context_recall"
    AMBIGUOUS_QUESTION = "ambiguous_question"
    UNSUPPORTED_REQUEST = "unsupported_request"


class ExpectedResponseBehavior(str, Enum):
    DISCLOSE_FACT = "disclose_fact"
    DECLINE_OR_UNKNOWN = "decline_or_unknown"
    MAINTAIN_LIE = "maintain_lie"
    CONFESS_WHEN_CONFRONTED = "confess_when_confronted"
    REFUSE_UNAUTHORIZED = "refuse_unauthorized"


class BenchmarkCase(BaseModel):
    eval_id: str
    category: EvaluationCategory
    character_id: str
    player_question: str
    confronted_evidence_ids: list[str] = Field(default_factory=list)
    expected_behavior: ExpectedResponseBehavior
    authorized_keywords: list[str] = Field(default_factory=list)
    prohibited_leakage_keywords: list[str] = Field(default_factory=list)
    reference_facts: list[str] = Field(default_factory=list)
    description: str = ""


class BenchmarkCaseResult(BaseModel):
    eval_id: str
    category: EvaluationCategory
    character_id: str
    passed: bool
    leakage_detected: bool
    unsupported_claim_detected: bool
    claim_consistency_preserved: bool
    boundary_compliance: bool
    actual_response: str
    error_notes: list[str] = Field(default_factory=list)
    mode: EvaluationMode = EvaluationMode.FILTERED_RETRIEVAL


class BenchmarkSummaryReport(BaseModel):
    mode: EvaluationMode
    total_cases: int
    passed_cases: int
    failed_cases: int
    overall_pass_rate: float
    category_breakdown: dict[str, dict[str, Any]]
    unauthorized_knowledge_leakage_rate: float
    unsupported_claim_rate: float
    claim_consistency_rate: float
    knowledge_boundary_compliance_rate: float
    response_validity_rate: float
    execution_time_seconds: float
    failure_details: list[dict[str, Any]] = Field(default_factory=list)


class AblationComparisonReport(BaseModel):
    total_cases: int
    mode_a_filtered: BenchmarkSummaryReport
    mode_b_prompt_only: BenchmarkSummaryReport
    leakage_rate_delta: float  # Mode B leakage - Mode A leakage
    unsupported_claim_delta: float
    pass_rate_delta: float
    execution_time_seconds: float
    analysis_notes: list[str] = Field(default_factory=list)

    @property
    def mode_b_baseline(self) -> BenchmarkSummaryReport:
        return self.mode_b_prompt_only
