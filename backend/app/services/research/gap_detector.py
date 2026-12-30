import re
import time
from typing import Any

from pydantic import BaseModel, Field

from app.agents.state import CoverageRow, ResearchCoverageMatrix
from app.services.research.relevance import _tokenize

_QUANT_RE = re.compile(r"\b\d+(?:\.\d+)?%|\$\s?\d+|\b\d+\s*(?:billion|million|gw|gpus?)\b", re.I)


class GapReport(BaseModel):
    """Structured research gap analysis and follow-up search recommendations."""

    critical_gaps: list[str] = Field(default_factory=list)
    follow_up_tasks: list[str] = Field(default_factory=list)
    has_critical_gaps: bool = False
    coverage_score: float = Field(ge=0.0, le=1.0, default=1.0)
    coverage_matrix: ResearchCoverageMatrix = Field(default_factory=ResearchCoverageMatrix)


class BudgetGuardrails(BaseModel):
    """Hard execution limits preventing infinite autonomous loops."""

    max_iterations: int = 3
    max_execution_seconds: int = 180
    token_budget: int = 120_000
    api_call_limit: int = 40
    min_sources_target: int = 10
    min_verified_claims_target: int = 3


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
    max_iterations = max(1, min(3, int(state.get("max_review_loops") or 1)))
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


def build_coverage_matrix(
    *,
    plan: list[dict[str, Any]] | None,
    plan_metadata: dict[str, Any] | None,
    sources: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    verified_claims: list[dict[str, Any]],
) -> ResearchCoverageMatrix:
    """Build a Research Coverage Matrix evaluating assigned, researched, verified, and complete areas."""
    areas: list[tuple[str, set[str]]] = []
    seen_area_keys: set[str] = set()

    for item in (plan or []):
        area_name = str(
            item.get("research_area") or item.get("agent_focus") or item.get("sub_question") or ""
        ).strip()
        if not area_name:
            continue
        norm = area_name.lower()
        if norm in seen_area_keys:
            continue
        seen_area_keys.add(norm)
        tokens = set(_tokenize(f"{area_name} {item.get('sub_question', '')} {item.get('search_query', '')}"))
        areas.append((area_name, tokens))

    req_areas = (plan_metadata or {}).get("completion_criteria", {}).get("required_areas") or []
    for req in req_areas:
        area_name = str(req).strip()
        if not area_name:
            continue
        norm = area_name.lower()
        if norm not in seen_area_keys:
            seen_area_keys.add(norm)
            areas.append((area_name, set(_tokenize(area_name))))

    if not areas:
        return ResearchCoverageMatrix(rows=[], coverage_percent=100.0 if sources else 0.0, missing_areas=[], is_complete=bool(sources))

    source_tokens_list = [
        (
            str(s.get("sub_question") or "").lower(),
            set(_tokenize(f"{s.get('title', '')} {s.get('snippet', '')} {s.get('sub_question', '')}")),
        )
        for s in sources
    ]
    finding_tokens_list = [
        (
            str(f.get("category") or "").lower(),
            set(_tokenize(f"{f.get('category', '')} {f.get('finding_text', '')}")),
        )
        for f in findings
    ]
    verified_claim_tokens = [
        (
            str(c.get("claim_category") or "").lower(),
            set(_tokenize(f"{c.get('claim_text', '')} {c.get('supporting_passage', '')}")),
        )
        for c in verified_claims
        if (c.get("verification_label") or c.get("verification_status") or c.get("verdict"))
        in {"verified", "supported", "partially_verified", "partially_supported"}
    ]

    rows: list[CoverageRow] = []
    missing_areas: list[str] = []
    complete_count = 0

    for area_name, area_tokens in areas:
        area_low = area_name.lower()
        src_hits = sum(
            1
            for sub_q, stok in source_tokens_list
            if (area_low in sub_q) or (area_tokens and len(area_tokens & stok) >= 1)
        )
        find_hits = sum(
            1
            for cat, ftok in finding_tokens_list
            if (cat and cat in area_low) or (area_tokens and len(area_tokens & ftok) >= 1)
        )
        claim_hits = sum(
            1
            for ccat, ctok in verified_claim_tokens
            if (ccat and ccat in area_low) or (area_tokens and len(area_tokens & ctok) >= 1)
        )

        researched = (src_hits > 0) or (find_hits > 0)
        verified = claim_hits > 0
        complete = researched and verified
        if complete:
            complete_count += 1
        else:
            missing_areas.append(area_name)

        note = (
            "Covered with verified claims."
            if complete
            else ("Researched, pending claim verification." if researched else "Not yet researched.")
        )
        rows.append(
            CoverageRow(
                research_area=area_name,
                assigned=True,
                researched=researched,
                verified=verified,
                complete=complete,
                source_count=src_hits,
                verified_claim_count=claim_hits,
                notes=note,
            )
        )

    coverage_pct = round((complete_count / len(rows)) * 100.0, 1) if rows else 0.0
    return ResearchCoverageMatrix(
        rows=rows,
        coverage_percent=coverage_pct,
        missing_areas=missing_areas,
        is_complete=(len(missing_areas) == 0),
    )


def format_coverage_matrix_markdown(matrix: ResearchCoverageMatrix | dict[str, Any]) -> str:
    """Render a ResearchCoverageMatrix as a readable Markdown table."""
    rows = matrix.rows if isinstance(matrix, ResearchCoverageMatrix) else list((matrix or {}).get("rows") or [])
    if not rows:
        return "No research coverage areas recorded."
    lines = [
        "| Research area | Assigned | Researched | Verified | Complete |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        d = r.model_dump() if isinstance(r, CoverageRow) else dict(r)
        lines.append(
            f"| {d.get('research_area', '')} | "
            f"{'Yes' if d.get('assigned') else 'No'} | "
            f"{'Yes' if d.get('researched') else 'No'} | "
            f"{'Yes' if d.get('verified') else 'No'} | "
            f"{'Yes' if d.get('complete') else 'No'} |"
        )
    return "\n".join(lines)


class GapDetector:
    """Identifies missing perspectives, quantitative data, policies, or coverage gaps."""

    def analyze(
        self,
        *,
        query: str,
        sources: list[dict[str, Any]],
        findings: list[dict[str, Any]],
        verified_claims: list[dict[str, Any]],
        contradictions: list[dict[str, Any]],
        plan: list[dict[str, Any]] | None = None,
        plan_metadata: dict[str, Any] | None = None,
    ) -> GapReport:
        gaps: list[str] = []
        follow_ups: list[str] = []
        q_tokens = set(_tokenize(query))

        categories = {str(s.get("source_category") or "web") for s in sources}
        if len(sources) < 2:
            gaps.append("Insufficient accepted source diversity (fewer than 2 independent sources).")
            follow_ups.append(f"{query} independent report analysis data")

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

        if (q_tokens & {"policy", "regulation", "government", "ai", "summit", "climate", "market", "economy"}) and not (
            categories & {"government", "international_org", "research"}
        ):
            gaps.append("Missing official policy, regulatory, or institutional perspective.")
            follow_ups.append(f"{query} policy regulation official framework")

        if (q_tokens & {"science", "scientific", "technology", "medical", "battery", "rag", "llm", "ai", "software", "developer", "coding"}) and "academic" not in categories:
            gaps.append("Missing peer-reviewed or academic literature perspective.")
            follow_ups.append(f"{query} academic research study paper")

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

        matrix = build_coverage_matrix(
            plan=plan,
            plan_metadata=plan_metadata,
            sources=sources,
            findings=findings,
            verified_claims=verified_claims,
        )
        for missing_area in matrix.missing_areas:
            gaps.append(f"Incomplete research area: {missing_area}")
            follow_ups.append(f"{query} {missing_area}")

        gap_penalty = max(0.0, min(1.0, 1.0 - 0.16 * len(gaps)))
        if matrix.rows:
            coverage = round(0.5 * (matrix.coverage_percent / 100.0) + 0.5 * gap_penalty, 4)
        else:
            coverage = round(gap_penalty, 4)

        return GapReport(
            critical_gaps=gaps,
            follow_up_tasks=list(dict.fromkeys(follow_ups))[:4],
            has_critical_gaps=len(gaps) > 0,
            coverage_score=coverage,
            coverage_matrix=matrix,
        )
