from datetime import datetime, timezone
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_generated_report,
)
from app.agents.state import ReportSectionsOutput, ResearchState
from app.services.llm import get_llm_provider

_WRITER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Report Writer Agent. "
    "Compose a rigorous, publication-quality research report grounded ONLY in the "
    "verified claims, analyst synthesis, and retrieved sources provided below. "
    "Never invent URLs, statistics, or citations not present in the evidence."
)


async def writer_node(state: ResearchState) -> ResearchState:
    """Compile verified claims, analysis, and citations into a final structured report."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    sources = list(state.get("sources") or [])
    analysis = dict(state.get("analysis") or {})
    verified_claims = list(state.get("verified_claims") or [])

    start = time.perf_counter()

    citations: list[dict[str, Any]] = [
        {
            "id": str(src.get("id") or f"src-{idx + 1}"),
            "title": str(src.get("title") or src.get("url") or f"Source {idx + 1}"),
            "url": str(src.get("url") or ""),
            "domain": str(src.get("domain") or ""),
        }
        for idx, src in enumerate(sources)
        if src.get("url")
    ]

    claims_text = "\n".join(
        f"- [{c.get('verification_status') or c.get('verdict', 'unsupported')}] "
        f"{c.get('claim_text', '')} (source: {c.get('supporting_url', 'none')})"
        for c in verified_claims
    )
    citations_text = "\n".join(
        f"[{idx + 1}] {c['title']} — {c['url']} ({c['domain']})"
        for idx, c in enumerate(citations)
    )

    prompt = (
        f"Research Query: {query}\n\n"
        f"Analyst Synthesis:\n{analysis}\n\n"
        f"Verified Claims:\n{claims_text or 'None'}\n\n"
        f"Available Citations:\n{citations_text or 'None'}"
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=ReportSectionsOutput,
            system_instruction=_WRITER_SYSTEM_INSTRUCTION,
            temperature=0.2,
        )
        parsed = llm_resp.parsed
        if parsed is None:
            raise RuntimeError("Report Writer received empty structured output.")

        structured_sections = {
            "introduction": parsed.introduction,
            "methodology": parsed.methodology,
            "findings": parsed.findings,
            "data_analysis": parsed.data_analysis,
            "opportunities": parsed.opportunities,
            "challenges": parsed.challenges,
            "conclusion": parsed.conclusion,
        }

        if project_id:
            report_payload = save_generated_report(
                project_id=project_id,
                executive_summary=parsed.executive_summary,
                structured_sections=structured_sections,
                citations=citations,
            )
        else:
            report_payload = {
                "id": "",
                "project_id": "",
                "version": 1,
                "executive_summary": parsed.executive_summary,
                "structured_sections": structured_sections,
                "citations": citations,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }

        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Report Writer",
                responsibility="Synthesize verified findings and citations into a structured deliverable.",
                status="completed",
                tasks_completed=1,
                duration_ms=duration_ms,
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="writing",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "agent_name": "Report Writer",
                "message": f"Generated final report version {report_payload.get('version', 1)}.",
            }
        )
        return {
            **state,
            "report": report_payload,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Report Writer",
                responsibility="Synthesize verified findings and citations into a structured deliverable.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Report Writer failed: {exc}")
        return {
            **state,
            "errors": errors,
        }
