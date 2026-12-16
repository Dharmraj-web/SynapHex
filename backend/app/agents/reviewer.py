from datetime import datetime, timezone
import time

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    update_project_status,
)
from app.agents.state import AgentTrace, ResearchState, ReviewerOutput
from app.services.llm import get_llm_provider
from app.services.research.gap_detector import (
    GapDetector,
    check_guardrails,
    update_budget_usage,
)

_REVIEWER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Critical Reviewer Agent. "
    "Evaluate whether the collected sources, analysis, and verified claims adequately "
    "answer the user's research question with balanced coverage and strong citation support. "
    "Set approved=true if coverage is solid enough for final report generation, or "
    "approved=false with concrete gaps and revision_instructions if another search pass is needed."
)


async def reviewer_node(state: ResearchState) -> ResearchState:
    """Critique evidence coverage, claim verification quality, and identify gaps."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    sources = list(state.get("sources") or [])
    findings = list(state.get("findings") or [])
    analysis = dict(state.get("analysis") or {})
    verified_claims = list(state.get("verified_claims") or [])
    contradictions = list(state.get("contradictions") or [])
    next_iteration = int(state.get("review_iteration") or 0) + 1
    max_loops = int(state.get("max_review_loops") or 1)

    start = time.perf_counter()
    if project_id:
        update_project_status(
            project_id,
            "reviewing",
            review_iteration_count=next_iteration,
        )

    gap_report = GapDetector().analyze(
        query=query,
        sources=sources,
        findings=findings,
        verified_claims=verified_claims,
        contradictions=contradictions,
    )

    prompt = (
        f"Research Query: {query}\n"
        f"Review Iteration: {next_iteration} / {max_loops}\n"
        f"Sources Collected: {len(sources)}\n"
        f"Findings Extracted: {len(findings)}\n"
        f"Verified Claims: {len(verified_claims)}\n"
        f"Detected Contradictions: {len(contradictions)}\n"
        f"Automated Gap Analysis: {gap_report.critical_gaps or 'No critical gaps flagged'}\n\n"
        f"Analysis Summary:\n{analysis}\n\n"
        f"Claim Verdicts:\n"
        + "\n".join(
            f"- [{c.get('verification_label') or c.get('verdict', 'unknown')}] {c.get('claim_text', '')}"
            for c in verified_claims
        )
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=ReviewerOutput,
            system_instruction=_REVIEWER_SYSTEM_INSTRUCTION,
            temperature=0.1,
        )
        parsed = llm_resp.parsed
        review_dict = parsed.model_dump() if parsed else {
            "approved": True,
            "quality_score": 0.75,
            "gaps": [],
            "revision_instructions": "",
        }
        merged_gaps = list(dict.fromkeys([*list(review_dict.get("gaps") or []), *gap_report.critical_gaps]))
        review_dict["gaps"] = merged_gaps
        review_dict["follow_up_tasks"] = gap_report.follow_up_tasks
        review_dict["coverage_score"] = gap_report.coverage_score

        updated_budget = update_budget_usage(
            state,
            tokens_delta=getattr(llm_resp, "input_tokens", 0) + getattr(llm_resp, "output_tokens", 0),
            api_calls_delta=1,
        )
        can_continue, guardrail_reason = check_guardrails(
            {**state, "review_iteration": next_iteration, "budget_state": updated_budget}
        )
        review_dict["guardrail_reason"] = guardrail_reason
        if not can_continue:
            review_dict["approved"] = True
        elif not review_dict.get("approved") and not review_dict.get("revision_instructions") and gap_report.follow_up_tasks:
            review_dict["revision_instructions"] = "; ".join(gap_report.follow_up_tasks)

        duration_ms = int((time.perf_counter() - start) * 1000)
        trace = AgentTrace(
            agent_name="Critical Reviewer",
            assigned_task=f"Audit coverage and citation quality (pass {next_iteration}/{max_loops})",
            sources_retrieved=len(sources),
            findings_produced=len(verified_claims),
            status="completed",
            duration_ms=duration_ms,
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Critical Reviewer",
                responsibility="Critique evidence coverage, citation completeness, and guide bounded revisions.",
                status="completed",
                tasks_completed=1,
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=len(sources),
                findings_produced=len(verified_claims),
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="review",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        decision = "approved" if review_dict.get("approved") else "revision requested"
        events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "agent_name": "Critical Reviewer",
                "message": f"Review pass {next_iteration} finished ({decision}).",
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "review_iteration": next_iteration,
            "review": review_dict,
            "budget_state": updated_budget,
            "agent_traces": traces,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Critical Reviewer",
                responsibility="Critique evidence coverage, citation completeness, and guide bounded revisions.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Critical Reviewer failed: {exc}")
        return {
            **state,
            "review_iteration": next_iteration,
            "review": {"approved": True, "quality_score": 0.0, "gaps": [], "revision_instructions": ""},
            "errors": errors,
        }
