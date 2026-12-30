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


class QualityGateThresholds(BaseModel):
    """Configurable engineering thresholds for the pre-PDF Research Quality Gate."""

    min_relevant_sources: int = 10
    min_strong_sources: int = 5
    min_claim_citation_pct: float = 95.0
    max_unsupported_claims: int = 0
    min_research_coverage_pct: float = 100.0
    require_fact_checking: bool = True
    require_critical_review: bool = True
    require_contradiction_analysis: bool = True


class QualityGateMetricCheck(BaseModel):
    """Single measurable threshold evaluation inside the Quality Gate."""

    metric: str
    target: str
    actual: str
    passed: bool
    responsible_agent: str = "researcher"


class QualityEvaluationResult(BaseModel):
    """Complete quality evaluation report with rubric scores, hard-fail gates, and engineering targets."""

    overall_score: float = Field(ge=0.0, le=100.0)
    quality_gate: str
    passed: bool
    hard_fail: bool = False
    hard_fail_reasons: list[str] = Field(default_factory=list)
    criteria_breakdown: list[CriterionScore] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    engineering_gate_passed: bool = False
    quality_gate_checks: list[QualityGateMetricCheck] = Field(default_factory=list)
    failed_criteria: list[str] = Field(default_factory=list)
    remediation_targets: list[str] = Field(default_factory=list)


def _gate_for_score(score: float) -> str:
    if score >= 90.0:
        return "Publish"
    if score >= 80.0:
        return "Publish with Limitations"
    if score >= 65.0:
        return "Additional Research Recommended"
    return "Incomplete"


class QualityEvaluatorAgent:
    """Independent quality evaluator scoring 8 weighted criteria and engineering quality gates."""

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
        coverage_matrix: dict[str, Any] | None = None,
        thresholds: QualityGateThresholds | None = None,
    ) -> QualityEvaluationResult:
        cfg = thresholds or QualityGateThresholds()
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

        # 0. Research Execution Gate (fail closed when no credible sources were retrieved)
        research_execution_failed = len(sources) == 0
        if research_execution_failed:
            hard_fails.append(
                "Research execution failed: 0 credible sources were retrieved and accepted."
            )

        # 1. Factual Accuracy (25%)
        total_claims = len(verified_claims)
        unsupported_count = 0
        cited_claims_count = 0
        if research_execution_failed:
            factual_score = 0.0
            factual_rationale = "Research execution failed with 0 sources; no factual claims verified."
        elif total_claims > 0:
            supported_count = sum(
                1
                for c in verified_claims
                if (c.get("verification_label") or c.get("verdict"))
                in {"verified", "supported", "partially_verified", "partially_supported"}
            )
            unsupported_count = sum(
                1
                for c in verified_claims
                if (c.get("verification_label") or c.get("verdict")) in {"unsupported", "unverified"}
            )
            cited_claims_count = sum(
                1
                for c in verified_claims
                if (c.get("supporting_source_ids") or c.get("supporting_url") or c.get("source_url"))
            )
            factual_score = (supported_count / total_claims) * 100.0
            factual_rationale = f"{supported_count}/{total_claims} claims verified or partially verified."
            if unsupported_count > 0 and unsupported_count >= total_claims / 2:
                hard_fails.append(
                    f"Unsupported critical conclusions: {unsupported_count}/{total_claims} claims lack source support."
                )
        else:
            factual_score = 45.0 if len(sources) > 0 else 0.0
            factual_rationale = "No verified claim ledger entries produced."
            if all_report_text.strip() and len(sources) > 0:
                hard_fails.append("Missing verified citations/claims for report conclusions.")

        # 2. Source Reliability (20%)
        cred_scores = [
            float(s["credibility_score"])
            for s in sources
            if s.get("credibility_score") is not None
        ]
        strong_sources_count = sum(1 for cs in cred_scores if cs >= 0.75)
        if cred_scores:
            avg_cred = sum(cred_scores) / len(cred_scores)
            reliability_score = min(100.0, avg_cred * 100.0)
            reliability_rationale = (
                f"Average source credibility is {avg_cred * 100:.0f}/100 across {len(cred_scores)} sources "
                f"({strong_sources_count} strong)."
            )
        elif sources:
            reliability_score = 70.0
            reliability_rationale = f"{len(sources)} accepted sources available without explicit credibility scores."
        else:
            reliability_score = 0.0
            reliability_rationale = "No accepted sources retrieved."

        # 3. Citation Accuracy (15%)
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
        matrix_pct = float((coverage_matrix or review.get("coverage_matrix") or {}).get("coverage_percent") or 0.0)
        coverage = float(review.get("coverage_score") or (0.85 if len(sources) >= 2 else 0.55))
        populated_sections = sum(1 for k, v in sections.items() if not k.startswith("_") and str(v or "").strip())
        completeness_score = min(
            100.0,
            0.6 * (coverage * 100.0) + 0.4 * min(100.0, (populated_sections / 7.0) * 100.0),
        )
        completeness_rationale = (
            f"{populated_sections} report sections populated; gap coverage score {coverage:.2f}."
        )

        # 5. Analytical Depth (10%)
        trends = len(analysis.get("key_trends") or [])
        opps = len(analysis.get("opportunities") or [])
        challenges = len(analysis.get("challenges") or [])
        num_findings = len(analysis.get("numerical_findings") or [])
        has_data_analysis = bool(str(analysis.get("data_analysis") or "").strip())
        depth_score = min(
            100.0,
            25.0 * (1 if has_data_analysis else 0)
            + 15.0 * min(5, trends + opps + challenges)
            + (15.0 if num_findings > 0 else 0.0),
        )
        depth_rationale = (
            f"Analysis includes {num_findings} numerical metrics, {trends} trends, "
            f"{opps} opportunities, and {challenges} challenges."
        )

        # 6. Contradiction Handling (5%)
        if research_execution_failed:
            contradiction_score = 0.0
            contradiction_rationale = "Contradiction analysis could not run because 0 sources were accepted."
        elif not contradictions:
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
        if research_execution_failed:
            clarity_score = 20.0 if word_count > 0 else 0.0
            clarity_rationale = "Empty or non-evidenced prose due to research execution failure."
        else:
            clarity_score = 92.0 if (exec_summary.strip() and word_count >= 60) else 60.0
            clarity_rationale = f"Structured executive summary and {word_count} total words across sections."

        # 8. Research Methodology (5%)
        has_methodology = bool(str(sections.get("methodology") or "").strip())
        completed_traces = sum(1 for t in agent_traces if t.get("status") == "completed")
        if research_execution_failed:
            methodology_score = 10.0
            methodology_rationale = "Research execution gate failed with 0 retrieved sources."
        else:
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

        # Engineering Quality Gate Threshold Checks (Section 12)
        trace_names = {str(t.get("agent_name") or "").lower(): str(t.get("status") or "") for t in agent_traces}
        fc_done = trace_names.get("fact checker") == "completed" or total_claims > 0
        cr_done = trace_names.get("critical reviewer") == "completed" or bool(review)
        cd_done = trace_names.get("contradiction detector") == "completed"
        claim_cit_pct = (cited_claims_count / total_claims * 100.0) if total_claims > 0 else 0.0
        effective_coverage_pct = matrix_pct if (coverage_matrix or review.get("coverage_matrix")) else round(coverage * 100.0, 1)

        gate_checks = [
            QualityGateMetricCheck(
                metric="Relevant sources",
                target=f">= {cfg.min_relevant_sources}",
                actual=str(len(sources)),
                passed=len(sources) >= cfg.min_relevant_sources,
                responsible_agent="researcher",
            ),
            QualityGateMetricCheck(
                metric="Strong sources (credibility >= 75)",
                target=f">= {cfg.min_strong_sources}",
                actual=str(strong_sources_count),
                passed=strong_sources_count >= cfg.min_strong_sources,
                responsible_agent="researcher",
            ),
            QualityGateMetricCheck(
                metric="Important claims with citations",
                target=f">= {cfg.min_claim_citation_pct:.0f}%",
                actual=f"{claim_cit_pct:.1f}%",
                passed=claim_cit_pct >= cfg.min_claim_citation_pct,
                responsible_agent="fact_checker",
            ),
            QualityGateMetricCheck(
                metric="Unsupported factual claims",
                target=f"<= {cfg.max_unsupported_claims}",
                actual=str(unsupported_count),
                passed=unsupported_count <= cfg.max_unsupported_claims,
                responsible_agent="fact_checker",
            ),
            QualityGateMetricCheck(
                metric="Research question coverage",
                target=f"{cfg.min_research_coverage_pct:.0f}%",
                actual=f"{effective_coverage_pct:.1f}%",
                passed=effective_coverage_pct >= cfg.min_research_coverage_pct,
                responsible_agent="researcher",
            ),
            QualityGateMetricCheck(
                metric="Fact-checking completed",
                target="Completed",
                actual="Completed" if fc_done else "Incomplete",
                passed=(not cfg.require_fact_checking) or fc_done,
                responsible_agent="fact_checker",
            ),
            QualityGateMetricCheck(
                metric="Critical review completed",
                target="Completed",
                actual="Completed" if cr_done else "Incomplete",
                passed=(not cfg.require_critical_review) or cr_done,
                responsible_agent="reviewer",
            ),
            QualityGateMetricCheck(
                metric="Contradiction analysis completed",
                target="Completed",
                actual="Completed" if cd_done else "Incomplete",
                passed=(not cfg.require_contradiction_analysis) or cd_done,
                responsible_agent="contradiction_detector",
            ),
        ]

        failed_criteria = [
            f"{chk.metric} (actual: {chk.actual}, target: {chk.target})"
            for chk in gate_checks
            if not chk.passed
        ]
        remediation_targets = list(
            dict.fromkeys(chk.responsible_agent for chk in gate_checks if not chk.passed)
        )
        if invalid_urls or not citations:
            if "writer" not in remediation_targets:
                remediation_targets.append("writer")

        engineering_gate_passed = len(failed_criteria) == 0 and len(hard_fails) == 0
        hard_fail = len(hard_fails) > 0
        if research_execution_failed:
            gate = "Research Execution Failed"
        elif hard_fail:
            gate = "Incomplete (Hard Fail)"
        else:
            gate = _gate_for_score(overall)
        passed = (not hard_fail) and overall >= 80.0

        recommendations: list[str] = list(hard_fails)
        for item in breakdown:
            if item.score < 75.0:
                recommendations.append(f"Improve {item.criterion}: {item.rationale}")
        for fc in failed_criteria:
            recommendations.append(f"Quality Gate threshold unmet: {fc}")

        return QualityEvaluationResult(
            overall_score=overall,
            quality_gate=gate,
            passed=passed,
            hard_fail=hard_fail,
            hard_fail_reasons=hard_fails,
            criteria_breakdown=breakdown,
            recommendations=list(dict.fromkeys(recommendations)),
            engineering_gate_passed=engineering_gate_passed,
            quality_gate_checks=gate_checks,
            failed_criteria=failed_criteria,
            remediation_targets=remediation_targets,
        )


async def quality_evaluator_node(state: ResearchState) -> ResearchState:
    """LangGraph node running QualityEvaluatorAgent on the drafted report."""
    project_id = state.get("project_id", "")
    started_iso = datetime.now(timezone.utc).isoformat()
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
        coverage_matrix=dict(state.get("coverage_matrix") or {}) or None,
    )
    eval_dict = result.model_dump()
    duration_ms = int((time.perf_counter() - start) * 1000)
    completed_iso = datetime.now(timezone.utc).isoformat()

    trace = AgentTrace(
        agent_name="Quality Evaluator",
        assigned_task="Score report across 8 weighted quality criteria and enforce quality gate",
        sources_retrieved=len(state.get("sources") or []),
        findings_produced=len(result.criteria_breakdown),
        status="completed",
        errors=result.hard_fail_reasons or result.failed_criteria[:3],
        duration_ms=duration_ms,
        start_time=started_iso,
        completion_time=completed_iso,
        contribution_to_report=(
            f"Quality score {result.overall_score:.1f}/100 ({result.quality_gate}); "
            f"Engineering gate: {'PASSED' if result.engineering_gate_passed else 'TARGETS UNMET'}."
        ),
    ).model_dump()

    if project_id:
        try:
            log_agent_execution(
                project_id=project_id,
                agent_name="Quality Evaluator",
                responsibility="Score final report across 8 rubric criteria and enforce quality gates.",
                status="completed",
                tasks_completed=len(result.criteria_breakdown),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=trace["sources_retrieved"],
                findings_produced=len(result.criteria_breakdown),
                errors=result.hard_fail_reasons,
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                contribution_to_report=trace["contribution_to_report"],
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
            "timestamp": completed_iso,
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
