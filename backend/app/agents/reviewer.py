from datetime import datetime, timezone
import time

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    update_project_status,
)
from app.agents.state import ResearchState, ReviewerOutput
from app.services.llm import get_llm_provider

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
    next_iteration = int(state.get("review_iteration") or 0) + 1
    max_loops = int(state.get("max_review_loops") or 1)

    start = time.perf_counter()
    if project_id:
        update_project_status(
            project_id,
            "reviewing",
            review_iteration_count=next_iteration,
        )

    prompt = (
        f"Research Query: {query}\n"
        f"Review Iteration: {next_iteration} / {max_loops}\n"
        f"Sources Collected: {len(sources)}\n"
        f"Findings Extracted: {len(findings)}\n"
        f"Verified Claims: {len(verified_claims)}\n\n"
        f"Analysis Summary:\n{analysis}\n\n"
        f"Claim Verdicts:\n"
        + "\n".join(
            f"- [{c.get('verdict', 'unknown')}] {c.get('claim_text', '')}"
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

        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Critical Reviewer",
                responsibility="Critique evidence coverage, citation completeness, and guide bounded revisions.",
                status="completed",
                tasks_completed=1,
                duration_ms=duration_ms,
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
        return {
            **state,
            "review_iteration": next_iteration,
            "review": review_dict,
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
