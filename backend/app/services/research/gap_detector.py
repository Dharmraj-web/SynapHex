import re
import time
from typing import Any

from pydantic import BaseModel, Field

from app.services.research.relevance import _tokenize

_QUANT_RE = re.compile(r"\b\d+(?:\.\d+)?%|\$\s?\d+|\b\d+\s*(?:billion|million|gw|gpus?)\b", re.I)


class GapReport(BaseModel):
    """Structured research gap analysis and follow-up search recommendations."""

    critical_gaps: list[str] = Field(default_factory=list)
    follow_up_tasks: list[str] = Field(default_factory=list)
    has_critical_gaps: bool = False
    coverage_score: float = Field(ge=0.0, le=1.0, default=1.0)


class BudgetGuardrails(BaseModel):
    """Hard execution limits preventing infinite autonomous loops."""

    max_iterations: int = 2
    max_execution_seconds: int = 180
    token_budget: int = 120_000
    api_call_limit: int = 40
    min_sources_target: int = 3
    min_verified_claims_target: int = 2


def update_budget_usage(
    state: dict[str, Any],
    *,
    tokens_delta: int = 0,
    api_calls_delta: int = 1,
) -> dict[str, Any]:
    """Return an updated budget_state dict tracking tokens, API calls, and start time."""
    budget = dict(state.get("budget_state") or {})
    if "started_at_monotonic" not in budget:
        budget["started_at_monotonic"] = time.monotonic()
    budget["tokens_used"] = int(budget.get("tokens_used") or 0) + max(0, tokens_delta)
    budget["api_calls_used"] = int(budget.get("api_calls_used") or 0) + max(0, api_calls_delta)
    return budget


def check_guardrails(state: dict[str, Any]) -> tuple[bool, str]:
    """Check whether another autonomous research iteration is permitted by hard guardrails."""
    review_iteration = int(state.get("review_iteration") or 0)
    max_iterations = int(state.get("max_review_loops") or 1)
    if review_iteration >= max_iterations:
        return False, f"Reached max_iterations ({review_iteration}/{max_iterations})."

    budget = dict(state.get("budget_state") or {})
    max_exec_sec = int(state.get("max_execution_seconds") or budget.get("max_execution_seconds") or 180)
    started_at = budget.get("started_at_monotonic")
    if started_at is not None:
        elapsed = time.monotonic() - float(started_at)
        if elapsed >= max_exec_sec:
            return False, f"Exceeded max_execution_seconds ({elapsed:.1f}s >= {max_exec_sec}s)."

    token_budget = int(state.get("token_budget") or budget.get("token_budget") or 120_000)
    tokens_used = int(budget.get("tokens_used") or 0)
    if tokens_used >= token_budget:
        return False, f"Reached token_budget ({tokens_used} >= {token_budget})."

    api_call_limit = int(state.get("api_call_limit") or budget.get("api_call_limit") or 40)
    api_calls_used = int(budget.get("api_calls_used") or 0)
    if api_calls_used >= api_call_limit:
        return False, f"Reached api_call_limit ({api_calls_used} >= {api_call_limit})."

    return True, "Within autonomous execution guardrails."


class GapDetector:
    """Identifies missing perspectives, quantitative data, policies, or regional coverage."""

    def analyze(
        self,
        *,
        query: str,
        sources: list[dict[str, Any]],
        findings: list[dict[str, Any]],
        verified_claims: list[dict[str, Any]],
        contradictions: list[dict[str, Any]],
    ) -> GapReport:
        gaps: list[str] = []
        follow_ups: list[str] = []
        q_tokens = set(_tokenize(query))

        categories = {str(s.get("source_category") or "web") for s in sources}
        if len(sources) < 2:
            gaps.append("Insufficient accepted source diversity (fewer than 2 independent sources).")
            follow_ups.append(f"{query} independent report analysis data")

        # Check quantitative evidence
        has_quant = any(
            _QUANT_RE.search(str(f.get("finding_text") or ""))
            for f in findings
        ) or any(
            str(c.get("metric_value") or "").strip()
            for c in verified_claims
        )
        if not has_quant and sources:
            gaps.append("Missing quantitative metrics, statistics, or measurable benchmarks.")
            follow_ups.append(f"{query} statistics metrics numbers benchmark")

        # Check policy/regulatory perspective when relevant
        if (q_tokens & {"policy", "regulation", "government", "ai", "summit", "climate", "market", "economy"}) and not (
            categories & {"government", "international_org", "research"}
        ):
            gaps.append("Missing official policy, regulatory, or institutional perspective.")
            follow_ups.append(f"{query} policy regulation official framework")

        # Check independent/academic balance
        if (q_tokens & {"science", "scientific", "technology", "medical", "battery", "rag", "llm", "ai"}) and "academic" not in categories:
            gaps.append("Missing peer-reviewed or academic literature perspective.")
            follow_ups.append(f"{query} academic research study paper")

        # Check unverified/conflicting claims needing deeper primary evidence
        unresolved = [
            c
            for c in verified_claims
            if (c.get("verification_label") or c.get("verdict")) in {"unsupported", "outdated"}
        ]
        if unresolved and len(unresolved) > len(verified_claims) / 2:
            gaps.append("Majority of extracted claims lack corroboration or rely on outdated sources.")
            follow_ups.append(f"{query} latest primary source 2026")

        if contradictions and "news" not in categories and "research" not in categories:
            gaps.append("Contradictions detected without independent analytical or journalistic cross-checks.")
            follow_ups.append(f"{query} independent analysis comparison")

        coverage = max(0.0, min(1.0, 1.0 - 0.18 * len(gaps)))
        return GapReport(
            critical_gaps=gaps,
            follow_up_tasks=follow_ups[:3],
            has_critical_gaps=len(gaps) > 0,
            coverage_score=round(coverage, 4),
        )
