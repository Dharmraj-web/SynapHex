from datetime import datetime, timezone
import time

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    update_project_status,
)
from app.agents.state import AgentTrace, AnalystOutput, ResearchState
from app.services.llm import get_llm_provider

_ANALYST_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Data Analyst Agent. "
    "Synthesize the collected research findings into structured key trends, "
    "quantitative/qualitative data analysis, strategic opportunities, and concrete challenges. "
    "Base your synthesis strictly on the supplied findings without inventing unsupported facts."
)


async def analyst_node(state: ResearchState) -> ResearchState:
    """Synthesize collected findings into trends, analysis, opportunities, and challenges."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    findings = list(state.get("findings") or [])

    start = time.perf_counter()
    if project_id:
        update_project_status(project_id, "analyzing")

    findings_text = "\n".join(
        f"- [{item.get('category', 'general')}] ({item.get('confidence_level', 'medium')}) "
        f"{item.get('finding_text', '')} (source: {item.get('source_url', 'unknown')})"
        for item in findings
    )
    prompt = (
        f"Research Query: {query}\n\n"
        f"Verified & Extracted Findings ({len(findings)} items):\n"
        f"{findings_text or 'No findings supplied.'}"
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=AnalystOutput,
            system_instruction=_ANALYST_SYSTEM_INSTRUCTION,
            temperature=0.2,
        )
        parsed = llm_resp.parsed
        analysis_dict = parsed.model_dump() if parsed else {}

        duration_ms = int((time.perf_counter() - start) * 1000)
        trace = AgentTrace(
            agent_name="Data Analyst",
            assigned_task="Synthesize findings into trends, analysis, opportunities, and challenges",
            sources_retrieved=len(state.get("sources") or []),
            findings_produced=len(findings),
            status="completed",
            duration_ms=duration_ms,
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Data Analyst",
                responsibility="Synthesize findings into trends, data analysis, opportunities, and challenges.",
                status="completed",
                tasks_completed=len(findings),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=trace["sources_retrieved"],
                findings_produced=len(findings),
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="analysis",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "agent_name": "Data Analyst",
                "message": "Synthesized key trends, opportunities, and challenges.",
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "analysis": analysis_dict,
            "agent_traces": traces,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Data Analyst",
                responsibility="Synthesize findings into trends, data analysis, opportunities, and challenges.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
                errors=[str(exc)],
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Data Analyst failed: {exc}")
        limitations = [*list(state.get("limitations") or []), f"Data Analyst limitation: {exc}"]
        traces = [
            *list(state.get("agent_traces") or []),
            AgentTrace(
                agent_name="Data Analyst",
                assigned_task="Synthesize findings",
                status="failed",
                errors=[str(exc)],
                duration_ms=duration_ms,
            ).model_dump(),
        ]
        return {
            **state,
            "agent_traces": traces,
            "limitations": limitations,
            "errors": errors,
        }
