from datetime import datetime, timezone
import re
import time
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.agents.persistence import log_agent_execution, update_report_quality_evaluation
from app.agents.state import AgentTrace, ResearchState
from app.services.research.url_utils import normalize_url

_URL_RE = re.compile(r"https?://[^\s\)\]>\"']+", re.IGNORECASE)


class CriterionScore(BaseModel):
    """Weighted evaluation score and rationale for a single quality rubric criterion."""

    criterion: str
    weight_percent: int
    score: float = Field(ge=0.0, le=100.0)
    weighted_points: float
    rationale: str


class QualityEvaluationResult(BaseModel):
    """Complete Phase 5 quality evaluation report with gates and hard-fail overrides."""

    overall_score: float = Field(ge=0.0, le=100.0)
    quality_gate: str
    passed: bool
    hard_fail: bool = False
    hard_fail_reasons: list[str] = Field(default_factory=list)
    criteria_breakdown: list[CriterionScore] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


def _gate_for_score(score: float) -> str:
    if score >= 90.0:
        return "Publish"
    if score >= 80.0:
        return "Publish with Limitations"
    if score >= 65.0:
        return "Additional Research Recommended"
    return "Incomplete"


class QualityEvaluatorAgent:
    """Independent quality evaluator scoring reports across 8 weighted criteria with hard-fail gates."""

    WEIGHTS = {
        "Factual Accuracy": 25,
        "Source Reliability": 20,
        "Citation Accuracy": 15,
        "Research Completeness": 15,
        "Analytical Depth": 10,
        "Contradiction Handling": 5,
        "Clarity & Readability": 5,
        "Research Methodology": 5,
    }

    def evaluate(
        self,
        *,
        report: dict[str, Any],
        sources: list[dict[str, Any]],
        verified_claims: list[dict[str, Any]],
        analysis: dict[str, Any],
        contradictions: list[dict[str, Any]],
        plan: list[dict[str, Any]],
        review: dict[str, Any],
        agent_traces: list[dict[str, Any]],
    ) -> QualityEvaluationResult:
        accepted_norm_urls = {
            normalize_url(str(s.get("url") or ""))
            for s in sources
            if s.get("url") and str(s.get("status") or "accepted") == "accepted"
        }

        sections = dict(report.get("structured_sections") or {})
        exec_summary = str(report.get("executive_summary") or "")
        all_report_text = "\n".join(
            [exec_summary, *(str(v or "") for v in sections.values())]
        )
        citations = list(report.get("citations") or [])

        hard_fails: list[str] = []

        # 1. Factual Accuracy (25%)
        total_claims = len(verified_claims)
        if total_claims > 0:
            supported_count = sum(
                1
                for c in verified_claims
                if (c.get("verification_label") or c.get("verdict"))
                in {"verified", "supported", "partially_verified", "partially_supported"}
            )
            unsupported_count = sum(
                1
                for c in verified_claims
                if (c.get("verification_label") or c.get("verdict")) == "unsupported"
            )
            factual_score = (supported_count / total_claims) * 100.0
            factual_rationale = f"{supported_count}/{total_claims} claims verified or partially verified."
            if unsupported_count > 0 and unsupported_count >= total_claims / 2:
                hard_fails.append(
                    f"Unsupported critical conclusions: {unsupported_count}/{total_claims} claims lack source support."
                )
        else:
            factual_score = 45.0 if len(sources) > 0 else 20.0
            factual_rationale = "No verified claim ledger entries produced."
            if all_report_text.strip() and len(sources) > 0:
                hard_fails.append("Missing verified citations/claims for report conclusions.")

        # 2. Source Reliability (20%)
        cred_scores = [
            float(s["credibility_score"])
            for s in sources
            if s.get("credibility_score") is not None
        ]
        if cred_scores:
            avg_cred = sum(cred_scores) / len(cred_scores)
            reliability_score = min(100.0, avg_cred * 100.0)
            reliability_rationale = f"Average accepted source credibility score is {avg_cred:.2f} across {len(cred_scores)} sources."
        elif sources:
            reliability_score = 70.0
            reliability_rationale = f"{len(sources)} accepted sources available without explicit credibility scores."
        else:
            reliability_score = 0.0
            reliability_rationale = "No accepted sources retrieved."

        # 3. Citation Accuracy (15%) — check inline URLs & citations list against accepted sources
        invalid_urls: list[str] = []
        for cit in citations:
            raw_url = str(cit.get("url") or "").strip()
            parsed_url = urlparse(raw_url)
            is_doc_uri = parsed_url.scheme == "doc" and bool(parsed_url.netloc)
            is_http_uri = parsed_url.scheme in {"http", "https"} and bool(parsed_url.netloc)
            if not raw_url or not (is_http_uri or is_doc_uri):
                invalid_urls.append(raw_url or "<empty>")
            elif accepted_norm_urls and normalize_url(raw_url) not in accepted_norm_urls:
                invalid_urls.append(raw_url)

        for inline_url in _URL_RE.findall(all_report_text):
            cleaned_inline = inline_url.rstrip(".,;:)")
            if accepted_norm_urls and normalize_url(cleaned_inline) not in accepted_norm_urls:
                invalid_urls.append(cleaned_inline)

        if invalid_urls:
            hard_fails.append(
                f"Fabricated or unaccepted citation URLs detected: {', '.join(invalid_urls[:3])}."
            )
            citation_score = 20.0
            citation_rationale = f"Found {len(invalid_urls)} invalid/unaccepted citation URL(s)."
        elif not citations:
            hard_fails.append("Missing citations for major claims (citations list is empty).")
            citation_score = 15.0
            citation_rationale = "Report contains zero citations."
        else:
            citation_score = 96.0
            citation_rationale = f"All {len(citations)} citations map cleanly to accepted sources."

        # 4. Research Completeness (15%)
        coverage = float(review.get("coverage_score") or (0.85 if len(sources) >= 2 else 0.55))
        populated_sections = sum(1 for v in sections.values() if str(v or "").strip())
        completeness_score = min(
            100.0,
            0.6 * (coverage * 100.0) + 0.4 * min(100.0, (populated_sections / max(1, 7)) * 100.0),
        )
        completeness_rationale = (
            f"{populated_sections} report sections populated; gap coverage score {coverage:.2f}."
        )

        # 5. Analytical Depth (10%)
        trends = len(analysis.get("key_trends") or [])
        opps = len(analysis.get("opportunities") or [])
        challenges = len(analysis.get("challenges") or [])
        has_data_analysis = bool(str(analysis.get("data_analysis") or "").strip())
        depth_score = min(100.0, 25.0 * (1 if has_data_analysis else 0) + 15.0 * min(5, trends + opps + challenges))
        depth_rationale = f"Analysis includes {trends} trends, {opps} opportunities, and {challenges} challenges."

        # 6. Contradiction Handling (5%)
        if not contradictions:
            contradiction_score = 90.0
            contradiction_rationale = "No unresolved cross-source contradictions detected."
        else:
            mentions_conflict = any(
                kw in all_report_text.lower()
                for kw in ("contradict", "conflict", "diverg", "however", "disagree", "perspective")
            )
            contradiction_score = 92.0 if mentions_conflict else 50.0
            contradiction_rationale = (
                "Report explicitly discusses detected cross-source contradictions."
                if mentions_conflict
                else "Contradictions were detected but not explicitly addressed in report text."
            )

        # 7. Clarity & Readability (5%)
        word_count = len(all_report_text.split())
        clarity_score = 92.0 if (exec_summary.strip() and word_count >= 60) else 60.0
        clarity_rationale = f"Structured executive summary and {word_count} total words across sections."

        # 8. Research Methodology (5%)
        has_methodology = bool(str(sections.get("methodology") or "").strip())
        completed_traces = sum(1 for t in agent_traces if t.get("status") == "completed")
        methodology_score = 95.0 if (has_methodology and completed_traces >= 1) else (75.0 if has_methodology else 45.0)
        methodology_rationale = (
            f"Methodology section documented with {completed_traces} completed agent trace(s)."
        )

        raw_items = [
            ("Factual Accuracy", factual_score, factual_rationale),
            ("Source Reliability", reliability_score, reliability_rationale),
            ("Citation Accuracy", citation_score, citation_rationale),
            ("Research Completeness", completeness_score, completeness_rationale),
            ("Analytical Depth", depth_score, depth_rationale),
            ("Contradiction Handling", contradiction_score, contradiction_rationale),
            ("Clarity & Readability", clarity_score, clarity_rationale),
            ("Research Methodology", methodology_score, methodology_rationale),
        ]

        breakdown: list[CriterionScore] = []
        total_points = 0.0
        for name, score, rationale in raw_items:
            w = self.WEIGHTS[name]
            pts = round((score * w) / 100.0, 2)
            total_points += pts
            breakdown.append(
                CriterionScore(
                    criterion=name,
                    weight_percent=w,
                    score=round(score, 2),
                    weighted_points=pts,
                    rationale=rationale,
                )
            )

        overall = round(max(0.0, min(100.0, total_points)), 2)
        hard_fail = len(hard_fails) > 0
        gate = "Incomplete (Hard Fail)" if hard_fail else _gate_for_score(overall)
        passed = (not hard_fail) and overall >= 80.0

        recommendations: list[str] = list(hard_fails)
        for item in breakdown:
            if item.score < 75.0:
                recommendations.append(f"Improve {item.criterion}: {item.rationale}")

        return QualityEvaluationResult(
            overall_score=overall,
            quality_gate=gate,
            passed=passed,
            hard_fail=hard_fail,
            hard_fail_reasons=hard_fails,
            criteria_breakdown=breakdown,
            recommendations=recommendations,
        )


async def quality_evaluator_node(state: ResearchState) -> ResearchState:
    """LangGraph node running QualityEvaluatorAgent on the drafted report."""
    project_id = state.get("project_id", "")
    start = time.perf_counter()

    evaluator = QualityEvaluatorAgent()
    result = evaluator.evaluate(
        report=dict(state.get("report") or {}),
        sources=list(state.get("sources") or []),
        verified_claims=list(state.get("verified_claims") or []),
        analysis=dict(state.get("analysis") or {}),
        contradictions=list(state.get("contradictions") or []),
        plan=list(state.get("plan") or []),
        review=dict(state.get("review") or {}),
        agent_traces=list(state.get("agent_traces") or []),
    )
    eval_dict = result.model_dump()
    duration_ms = int((time.perf_counter() - start) * 1000)

    trace = AgentTrace(
        agent_name="Quality Evaluator",
        assigned_task="Score report across 8 weighted quality criteria and enforce hard-fail gates",
        sources_retrieved=len(state.get("sources") or []),
        findings_produced=len(result.criteria_breakdown),
        status="completed",
        errors=result.hard_fail_reasons,
        duration_ms=duration_ms,
    ).model_dump()

    if project_id:
        try:
            log_agent_execution(
                project_id=project_id,
                agent_name="Quality Evaluator",
                responsibility="Score final report across 8 rubric criteria and enforce citation hard-fails.",
                status="completed",
                tasks_completed=len(result.criteria_breakdown),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=trace["sources_retrieved"],
                findings_produced=len(result.criteria_breakdown),
                errors=result.hard_fail_reasons,
            )
        except Exception:
            pass

    report = dict(state.get("report") or {})
    if report:
        report["quality_evaluation"] = eval_dict
        if project_id and report.get("id"):
            try:
                update_report_quality_evaluation(str(report["id"]), eval_dict)
            except Exception:
                pass

    events = list(state.get("events") or [])
    events.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent_name": "Quality Evaluator",
            "message": f"Quality Score: {result.overall_score:.1f}/100 ({result.quality_gate}).",
        }
    )
    return {
        **state,
        "report": report,
        "quality_evaluation": eval_dict,
        "agent_traces": [*list(state.get("agent_traces") or []), trace],
        "events": events,
    }
