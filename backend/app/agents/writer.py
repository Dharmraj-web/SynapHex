from datetime import datetime, timezone
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_generated_report,
)
from app.agents.state import AgentTrace, ReportSectionsOutput, ResearchState
from app.services.export import CitationValidator
from app.services.llm import get_llm_provider

_WRITER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Report Writer Agent. "
    "Compose a rigorous, publication-quality research report grounded ONLY in the "
    "verified claims, contradiction records, analyst synthesis, and retrieved sources provided below. "
    "Cite verified claim IDs or numbered source markers [1], [2] inline. "
    "Never invent URLs, statistics, or citations not present in the evidence. "
    "Populate applicable extended sections (objectives, background, comparative_analysis, "
    "contradictory_evidence, stakeholder_perspectives, implications, limitations, research_gaps, appendix) "
    "when relevant to the query."
)


def _format_contradictions(contradictions: list[dict[str, Any]]) -> str:
    if not contradictions:
        return ""
    lines = []
    for idx, c in enumerate(contradictions, start=1):
        lines.append(
            f"{idx}. **{c.get('topic', 'Conflict')}** ({c.get('conflict_reason', 'disagreement')}): "
            f"Position A: {c.get('claim_a', '')} ({c.get('source_a_url', '')}) vs. "
            f"Position B: {c.get('claim_b', '')} ({c.get('source_b_url', '')}). "
            f"Analysis: {c.get('analysis', '')}"
        )
    return "\n".join(lines)


async def writer_node(state: ResearchState) -> ResearchState:
    """Compile verified claims, analysis, and validated citations into a dynamic report."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    language = str(state.get("language") or "en").strip().lower()
    mode = str(state.get("mode") or state.get("depth") or "standard")
    sources = list(state.get("sources") or [])
    plan = list(state.get("plan") or [])
    analysis = dict(state.get("analysis") or {})
    verified_claims = list(state.get("verified_claims") or [])
    contradictions = list(state.get("contradictions") or [])
    review = dict(state.get("review") or {})
    limitations_list = list(state.get("limitations") or [])
    metrics = dict(state.get("source_metrics") or {})

    start = time.perf_counter()

    raw_citations: list[dict[str, Any]] = [
        {
            "id": str(src.get("id") or f"src-{idx + 1}"),
            "title": str(src.get("title") or src.get("url") or f"Source {idx + 1}"),
            "url": str(src.get("url") or ""),
            "domain": str(src.get("domain") or ""),
            "source_category": src.get("source_category"),
            "credibility_score": src.get("credibility_score"),
            "provider": src.get("provider"),
            "supporting_passage": str(src.get("snippet") or ""),
        }
        for idx, src in enumerate(sources)
        if src.get("url")
    ]

    claims_text = "\n".join(
        f"- [claim_id={c.get('claim_id') or c.get('id') or f'claim-{idx + 1}'} | "
        f"{c.get('verification_label') or c.get('verification_status') or c.get('verdict', 'unsupported')}] "
        f"{c.get('claim_text', '')} (source: {c.get('supporting_url') or c.get('source_url') or 'none'})"
        for idx, c in enumerate(verified_claims)
    )
    citations_text = "\n".join(
        f"[{idx + 1}] {c['title']} — {c['url']} ({c['domain']})"
        for idx, c in enumerate(raw_citations)
    )
    contradictions_text = _format_contradictions(contradictions)
    lang_directive = (
        "Write the entire report in Hindi (Devanagari script) while preserving URLs and technical identifiers verbatim."
        if language == "hi"
        else "Write the report in clear, precise English."
    )

    prompt = (
        f"Research Query: {query}\n"
        f"Output Language Instruction: {lang_directive}\n\n"
        f"Analyst Synthesis:\n{analysis}\n\n"
        f"Verified Claims:\n{claims_text or 'None'}\n\n"
        f"Detected Contradictions:\n{contradictions_text or 'None'}\n\n"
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

        questions_md = "\n".join(
            f"- {item.get('sub_question')}"
            for item in plan
            if item.get("sub_question")
        )
        gaps_md = "\n".join(f"- {g}" for g in (review.get("gaps") or []))
        limitations_md = "\n".join(
            dict.fromkeys(
                [
                    *( [parsed.limitations] if parsed.limitations else [] ),
                    *(f"- {lim}" for lim in limitations_list),
                ]
            )
        )
        contradiction_section = parsed.contradictory_evidence or contradictions_text
        metadata_md = (
            f"Mode: {mode} | Language: {language} | "
            f"Sources Discovered: {metrics.get('sources_discovered', len(sources))} | "
            f"Sources Accepted: {len(sources)} | "
            f"Verified Claims: {len(verified_claims)}"
        )

        structured_sections: dict[str, Any] = {
            "metadata": metadata_md,
            "objectives": parsed.objectives or f"Investigate and synthesize evidence-grounded insights for: {query}",
            "questions": questions_md or f"- {query}",
            "introduction": parsed.introduction,
            "background": parsed.background,
            "methodology": parsed.methodology,
            "findings": parsed.findings,
            "data_analysis": parsed.data_analysis,
            "comparative_analysis": parsed.comparative_analysis,
            "contradictory_evidence": contradiction_section,
            "stakeholder_perspectives": parsed.stakeholder_perspectives,
            "opportunities": parsed.opportunities,
            "challenges": parsed.challenges,
            "implications": parsed.implications,
            "conclusion": parsed.conclusion,
            "limitations": limitations_md,
            "research_gaps": parsed.research_gaps or gaps_md,
            "appendix": parsed.appendix,
        }
        # Keep only populated sections (preserving core 7 always)
        core_keys = {
            "introduction",
            "methodology",
            "findings",
            "data_analysis",
            "opportunities",
            "challenges",
            "conclusion",
        }
        structured_sections = {
            k: v
            for k, v in structured_sections.items()
            if k in core_keys or (isinstance(v, str) and v.strip())
        }

        citation_check = CitationValidator().validate(
            sections={"executive_summary": parsed.executive_summary, **structured_sections},
            citations=raw_citations,
            accepted_sources=sources,
            verified_claims=verified_claims,
        )
        citations = citation_check.validated_citations or raw_citations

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

        report_payload["citation_validation"] = {
            "valid": citation_check.valid,
            "removed_unaccepted_urls": citation_check.removed_unaccepted_urls,
            "out_of_range_markers": citation_check.out_of_range_markers,
        }

        duration_ms = int((time.perf_counter() - start) * 1000)
        trace = AgentTrace(
            agent_name="Report Writer",
            assigned_task="Synthesize verified claims, contradictions, and citations into final report",
            sources_retrieved=len(citations),
            findings_produced=len(verified_claims),
            status="completed",
            duration_ms=duration_ms,
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Report Writer",
                responsibility="Synthesize verified findings and citations into a structured deliverable.",
                status="completed",
                tasks_completed=1,
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=len(citations),
                findings_produced=len(verified_claims),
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
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "report": report_payload,
            "agent_traces": traces,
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
                errors=[str(exc)],
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Report Writer failed: {exc}")
        return {
            **state,
            "errors": errors,
        }
