from datetime import datetime, timezone
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_verified_claims,
    update_project_status,
)
from app.agents.state import FactCheckerOutput, ResearchState
from app.services.llm import get_llm_provider

_FACT_CHECKER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Fact Checker Agent. "
    "Cross-check factual findings against the collected primary sources. "
    "For each claim, assign verdict as one of: 'supported', 'partially_supported', "
    "'unsupported', or 'contradicted', along with a confidence_score in [0.0, 1.0], "
    "the verbatim supporting_url from the source list (or null if unsupported), and brief notes."
)


async def fact_checker_node(state: ResearchState) -> ResearchState:
    """Verify extracted findings against retrieved sources and record claims."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    findings = list(state.get("findings") or [])
    sources = list(state.get("sources") or [])

    start = time.perf_counter()
    if project_id:
        update_project_status(project_id, "analyzing")

    sources_block = "\n".join(
        f"- {src.get('title', 'Untitled')} | URL: {src.get('url', '')} | Snippet: {src.get('snippet', '')}"
        for src in sources
    )
    findings_block = "\n".join(
        f"- [{item.get('category', 'general')}] {item.get('finding_text', '')} (claimed URL: {item.get('source_url', '')})"
        for item in findings
    )

    prompt = (
        f"Research Query: {query}\n\n"
        f"Collected Sources ({len(sources)}):\n{sources_block or 'None'}\n\n"
        f"Findings to Verify ({len(findings)}):\n{findings_block or 'None'}"
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=FactCheckerOutput,
            system_instruction=_FACT_CHECKER_SYSTEM_INSTRUCTION,
            temperature=0.1,
        )
        parsed = llm_resp.parsed
        claims_payload: list[dict[str, Any]] = [
            claim.model_dump() for claim in (parsed.verified_claims if parsed else [])
        ]

        if project_id and claims_payload:
            save_verified_claims(project_id, claims_payload)

        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Fact Checker",
                responsibility="Cross-check findings against collected sources and score claim support.",
                status="completed",
                tasks_completed=len(claims_payload),
                duration_ms=duration_ms,
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="verification",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "agent_name": "Fact Checker",
                "message": f"Verified {len(claims_payload)} claims against retrieved sources.",
            }
        )
        return {
            **state,
            "verified_claims": claims_payload,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Fact Checker",
                responsibility="Cross-check findings against collected sources and score claim support.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Fact Checker failed: {exc}")
        return {
            **state,
            "errors": errors,
        }
