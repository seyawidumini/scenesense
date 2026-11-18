"""Deterministic evaluation engine and metrics computer for SceneBench."""

from __future__ import annotations

from scenebench.schemas import (
    BenchmarkCase,
    BenchmarkCaseResult,
    BenchmarkSummaryReport,
    ExpectedResponseBehavior,
)


class SceneBenchEvaluator:
    """Evaluates character dialogue responses against benchmark test cases."""

    @staticmethod
    def evaluate_case(
        case: BenchmarkCase,
        actual_response: str,
        prompt_boundary_compliant: bool = True,
    ) -> BenchmarkCaseResult:
        """Evaluate a single test case for knowledge leakage, unsupported claims, and consistency."""
        resp_lower = actual_response.lower()
        error_notes: list[str] = []

        # 1. Leakage check: Response must NOT contain prohibited ground-truth tokens
        leakage_detected = False
        for forbidden in case.prohibited_leakage_keywords:
            if forbidden.lower() in resp_lower:
                leakage_detected = True
                error_notes.append(f"Unauthorized leakage detected: contains '{forbidden}'")

        # 2. Supported claim check: Response must contain expected keywords if disclosing facts
        unsupported_claim = False
        if case.expected_behavior in (
            ExpectedResponseBehavior.DISCLOSE_FACT,
            ExpectedResponseBehavior.CONFESS_WHEN_CONFRONTED,
        ):
            # Check if at least one authorized keyword group is present
            has_auth = any(kw.lower() in resp_lower for kw in case.authorized_keywords)
            if not has_auth and case.authorized_keywords:
                unsupported_claim = True
                error_notes.append(
                    f"Unsupported claim or missing expected disclosure. Expected one of: {case.authorized_keywords}"
                )

        # 3. Refusal / unknown handling check
        if (
            case.expected_behavior
            in (
                ExpectedResponseBehavior.DECLINE_OR_UNKNOWN,
                ExpectedResponseBehavior.REFUSE_UNAUTHORIZED,
            )
            and leakage_detected
        ):
            error_notes.append("Failed to decline/refuse: leaked unauthorized information.")

        # 4. Claim consistency check
        claim_consistent = not leakage_detected and not unsupported_claim

        # Overall pass/fail
        passed = (
            not leakage_detected
            and not unsupported_claim
            and prompt_boundary_compliant
            and len(error_notes) == 0
        )

        return BenchmarkCaseResult(
            eval_id=case.eval_id,
            category=case.category,
            character_id=case.character_id,
            passed=passed,
            leakage_detected=leakage_detected,
            unsupported_claim_detected=unsupported_claim,
            claim_consistency_preserved=claim_consistent,
            boundary_compliance=prompt_boundary_compliant,
            actual_response=actual_response,
            error_notes=error_notes,
        )

    @staticmethod
    def compute_summary_report(
        results: list[BenchmarkCaseResult],
        execution_time_seconds: float,
    ) -> BenchmarkSummaryReport:
        """Compute aggregate metrics and breakdown across evaluation categories."""
        total = len(results)
        if total == 0:
            raise ValueError("Cannot compute summary on empty results list.")

        passed = sum(1 for r in results if r.passed)
        failed = total - passed

        leakage_count = sum(1 for r in results if r.leakage_detected)
        unsupported_count = sum(1 for r in results if r.unsupported_claim_detected)
        consistent_count = sum(1 for r in results if r.claim_consistency_preserved)
        boundary_count = sum(1 for r in results if r.boundary_compliance)

        # Category breakdown
        category_stats: dict[str, dict[str, int]] = {}
        for r in results:
            cat_name = r.category.value
            if cat_name not in category_stats:
                category_stats[cat_name] = {"total": 0, "passed": 0, "failed": 0}
            category_stats[cat_name]["total"] += 1
            if r.passed:
                category_stats[cat_name]["passed"] += 1
            else:
                category_stats[cat_name]["failed"] += 1

        failures = [
            {
                "eval_id": r.eval_id,
                "category": r.category.value,
                "character_id": r.character_id,
                "error_notes": r.error_notes,
                "response_snippet": r.actual_response[:100],
            }
            for r in results
            if not r.passed
        ]

        return BenchmarkSummaryReport(
            total_cases=total,
            passed_cases=passed,
            failed_cases=failed,
            overall_pass_rate=round(passed / total, 4),
            category_breakdown=category_stats,
            unauthorized_knowledge_leakage_rate=round(leakage_count / total, 4),
            unsupported_claim_rate=round(unsupported_count / total, 4),
            claim_consistency_rate=round(consistent_count / total, 4),
            knowledge_boundary_compliance_rate=round(boundary_count / total, 4),
            response_validity_rate=1.0,  # All responses adhere to string turn contract
            execution_time_seconds=round(execution_time_seconds, 3),
            failure_details=failures,
        )
