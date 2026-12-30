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
from app.services.research.gap_detector import format_coverage_matrix_markdown

_WRITER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Principal Research Report Writer. "
    "Produce a serious, publication-grade research intelligence report grounded STRICTLY in the "
    "verified claims, contradiction records, quantitative analyst tables, and accepted sources provided.\n"
    "STRICT INTEGRITY RULES:\n"
    "1. Cite numbered source markers [1], [2] directly beside every factual claim.\n"
    "2. NEVER fabricate URLs, statistics, authors, dates, or unsupported factual assertions.\n"
    "3. Explicitly distinguish verified FACTS, analytical INTERPRETATIONS, and evidence-based FORECASTS "
    "(never express absolute certainty about future predictions).\n"
    "4. Do NOT claim comprehensive coverage if the Research Coverage Matrix shows incomplete areas.\n"
    "5. Populate ALL structured sections: objectives, questions, introduction, background, methodology, "
    "findings, evidence_based_analysis, data_analysis, comparative_analysis, contradictory_evidence, "
    "stakeholder_perspectives, opportunities, challenges, implications, conclusion, limitations, "
    "research_gaps, appendix, plus confidence_assessments for every major conclusion."
)


def _format_contradictions(contradictions: list[dict[str, Any]]) -> str:
    if not contradictions:
        return "No direct cross-source factual contradictions were detected across retrieved sources."
    lines = []
    for idx, c in enumerate(contradictions, start=1):
        lines.append(
            f"{idx}. **{c.get('topic', 'Conflict')}** ({c.get('conflict_reason', 'disagreement')}): "
            f"Position A: {c.get('claim_a', '')} ({c.get('source_a_url', '')}) vs. "
            f"Position B: {c.get('claim_b', '')} ({c.get('source_b_url', '')}). "
            f"Analysis: {c.get('analysis', '')}"
        )
    return "\n".join(lines)


def _format_confidence_assessments(assessments: list[dict[str, Any]]) -> str:
    if not assessments:
        return ""
    lines = ["### Conclusion Confidence & Uncertainty Assessment", ""]
    for idx, item in enumerate(assessments, start=1):
        ctype = str(item.get("statement_type") or "interpretation").upper()
        conf = str(item.get("confidence_level") or "medium").upper()
        lines.append(f"**{idx}. [{ctype} | Confidence: {conf}]** {item.get('conclusion', '')}")
        supp = ", ".join(item.get("supporting_evidence") or []) or "None cited"
        contra = ", ".join(item.get("contradictory_evidence") or []) or "None identified"
        lims = ", ".join(item.get("evidence_limitations") or []) or "None noted"
        lines.append(f"- Supporting Evidence: {supp}")
        lines.append(f"- Contradictory Evidence: {contra}")
        lines.append(f"- Evidence Limitations: {lims}")
        if item.get("reasoning"):
            lines.append(f"- Reasoning: {item['reasoning']}")
        lines.append("")
    return "\n".join(lines).strip()


def _format_source_quality_summary(citations: list[dict[str, Any]]) -> str:
    if not citations:
        return "No external sources accepted."
    lines = [
        "| # | Source | Category | Published | Credibility |",
        "|---|---|---|---|---|",
    ]
    for idx, c in enumerate(citations, start=1):
        title = str(c.get("title") or c.get("url") or f"Source {idx}")[:65].replace("|", "/")
        cat = str(c.get("source_category") or "web")
        pub = str(c.get("published_date") or "Unavailable")[:10]
        score_100 = c.get("credibility_score_100")
        tier = c.get("credibility_tier") or ""
        if score_100 is not None:
            cred_str = f"{score_100}/100 ({tier})".strip()
        elif c.get("credibility_score") is not None:
            cred_str = f"{float(c['credibility_score']) * 100:.0f}/100"
        else:
            cred_str = "Unavailable"
        lines.append(f"| [{idx}] | {title} | {cat} | {pub} | {cred_str} |")
    return "\n".join(lines)


async def writer_node(state: ResearchState) -> ResearchState:
    """Compile verified claims, statistical tables, coverage matrix, and validated citations into a report."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    language = str(state.get("language") or "en").strip().lower()
    mode = str(state.get("mode") or state.get("depth") or "standard")
    sources = list(state.get("sources") or [])
    plan = list(state.get("plan") or [])
    plan_metadata = dict(state.get("plan_metadata") or {})
    analysis = dict(state.get("analysis") or {})
    verified_claims = list(state.get("verified_claims") or [])
    contradictions = list(state.get("contradictions") or [])
    coverage_matrix = dict(state.get("coverage_matrix") or {})
    review = dict(state.get("review") or {})
    limitations_list = list(state.get("limitations") or [])
    rag_excluded = list(state.get("rag_excluded_sources") or [])
    metrics = dict(state.get("source_metrics") or {})

    started_iso = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()

    raw_citations: list[dict[str, Any]] = [
        {
            "id": str(src.get("id") or f"src-{idx + 1}"),
            "title": str(src.get("title") or src.get("url") or f"Source {idx + 1}"),
            "url": str(src.get("url") or ""),
            "domain": str(src.get("domain") or ""),
            "source_category": src.get("source_category"),
            "credibility_score": src.get("credibility_score"),
            "credibility_score_100": src.get("credibility_score_100"),
            "credibility_tier": src.get("credibility_tier"),
            "published_date": src.get("published_date") or src.get("published_at"),
            "author": src.get("author"),
            "organization": src.get("organization") or src.get("publisher"),
            "provider": src.get("provider"),
            "supporting_passage": str(src.get("snippet") or ""),
        }
        for idx, src in enumerate(sources)
        if src.get("url")
    ]

    claims_text = "\n".join(
        f"- [claim_id={c.get('claim_id') or c.get('id') or f'claim-{idx + 1}'} | "
        f"{c.get('verification_label') or c.get('verification_status') or c.get('verdict', 'unsupported')} | "
        f"conf={c.get('confidence_score', 0.5)}] "
        f"{c.get('claim_text', '')} (source: {c.get('supporting_url') or c.get('source_url') or 'none'}; "
        f"notes: {c.get('fact_checker_explanation') or c.get('notes', '')})"
        for idx, c in enumerate(verified_claims)
    )
    citations_text = "\n".join(
        f"[{idx + 1}] {c['title']} — {c['url']} ({c['domain']} | "
        f"published: {c.get('published_date') or 'Unavailable'} | "
        f"credibility: {c.get('credibility_score_100', 'n/a')}/100)"
        for idx, c in enumerate(raw_citations)
    )
    contradictions_text = _format_contradictions(contradictions)
    coverage_md = format_coverage_matrix_markdown(coverage_matrix) if coverage_matrix else ""
    lang_directive = (
        "Write the entire report in Hindi (Devanagari script) while preserving URLs and technical identifiers verbatim."
        if language == "hi"
        else "Write the report in clear, precise, formal research English."
    )

    prompt = (
        f"Research Query: {query}\n"
        f"Output Language Instruction: {lang_directive}\n\n"
        f"Research Objectives:\n{plan_metadata.get('research_objectives') or 'Derive from query and plan'}\n\n"
        f"Analyst Synthesis & Statistical Table:\n{analysis}\n\n"
        f"Verified Claims Ledger ({len(verified_claims)} claims):\n{claims_text or 'None'}\n\n"
        f"Detected Contradictions:\n{contradictions_text}\n\n"
        f"Research Coverage Matrix:\n{coverage_md or 'Not computed'}\n\n"
        f"Critical Reviewer Feedback:\n{review}\n\n"
        f"Available Citations ({len(raw_citations)}):\n{citations_text or 'None'}"
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=ReportSectionsOutput,
            system_instruction=_WRITER_SYSTEM_INSTRUCTION,
            temperature=0.15,
        )
        parsed = llm_resp.parsed
        if parsed is None:
            raise RuntimeError("Report Writer received empty structured output.")

        objectives_md = parsed.objectives or "\n".join(
            f"- {o.get('description')}"
            for o in (plan_metadata.get("research_objectives") or [])
            if o.get("description")
        ) or f"Investigate and synthesize evidence-grounded insights for: {query}"

        questions_md = parsed.questions or "\n".join(
            f"- {item.get('sub_question')}"
            for item in plan
            if item.get("sub_question")
        ) or f"- {query}"

        gaps_list = list(review.get("gaps") or [])
        missing_areas = list((coverage_matrix or {}).get("missing_areas") or [])
        gaps_md = "\n".join(
            dict.fromkeys(
                [
                    *([parsed.research_gaps] if parsed.research_gaps else []),
                    *(f"- {g}" for g in gaps_list),
                    *(f"- Incomplete coverage area: {m}" for m in missing_areas),
                ]
            )
        )
        if coverage_md:
            gaps_md = f"{gaps_md}\n\n### Research Coverage Matrix\n\n{coverage_md}".strip()

        stat_table = str(analysis.get("comparison_table_markdown") or "").strip()
        data_analysis_md = parsed.data_analysis
        if stat_table and stat_table not in data_analysis_md:
            data_analysis_md = f"{data_analysis_md}\n\n### Comparative Quantitative Table\n\n{stat_table}".strip()
        if analysis.get("insufficient_quantitative_evidence") and "Insufficient quantitative evidence was available." not in data_analysis_md:
            data_analysis_md = f"Insufficient quantitative evidence was available.\n\n{data_analysis_md}".strip()

        limitations_md = "\n".join(
            dict.fromkeys(
                [
                    *([parsed.limitations] if parsed.limitations else []),
                    *(f"- {lim}" for lim in limitations_list),
                ]
            )
        )
        if missing_areas:
            limitations_md = (
                f"**Completeness Notice:** Research coverage is {coverage_matrix.get('coverage_percent', 0)}% "
                f"(incomplete areas: {', '.join(missing_areas)}).\n\n{limitations_md}"
            ).strip()

        confidence_md = _format_confidence_assessments(
            [c.model_dump() for c in (parsed.confidence_assessments or [])]
        )
        conclusion_md = parsed.conclusion
        if confidence_md:
            conclusion_md = f"{conclusion_md}\n\n{confidence_md}".strip()

        source_quality_table = _format_source_quality_summary(raw_citations)
        appendix_parts = [parsed.appendix] if parsed.appendix else []
        appendix_parts.append(f"### Source Credibility Evaluation Summary\n\n{source_quality_table}")
        if rag_excluded:
            excluded_lines = "\n".join(
                f"- {r.get('title', 'Document')}: {r.get('decision_reason', 'Off-topic')}"
                for r in rag_excluded
            )
            appendix_parts.append(f"### Excluded User Documents (RAG Relevance Filter)\n\n{excluded_lines}")
        appendix_md = "\n\n".join(p for p in appendix_parts if p and p.strip())

        contradiction_section = parsed.contradictory_evidence or contradictions_text
        metadata_md = (
            f"Mode: {mode} | Language: {language} | "
            f"Sources Discovered: {metrics.get('sources_discovered', len(sources))} | "
            f"Sources Accepted: {len(sources)} | "
            f"Verified Claims: {len(verified_claims)} | "
            f"Revision Cycles: {int(state.get('review_iteration') or 0)}"
        )

        structured_sections: dict[str, Any] = {
            "metadata": metadata_md,
            "objectives": objectives_md,
            "questions": questions_md,
            "introduction": parsed.introduction,
            "background": parsed.background,
            "methodology": parsed.methodology,
            "findings": parsed.findings,
            "evidence_based_analysis": parsed.evidence_based_analysis,
            "data_analysis": data_analysis_md,
            "comparative_analysis": parsed.comparative_analysis,
            "contradictory_evidence": contradiction_section,
            "stakeholder_perspectives": parsed.stakeholder_perspectives,
            "opportunities": parsed.opportunities,
            "challenges": parsed.challenges,
            "implications": parsed.implications,
            "conclusion": conclusion_md,
            "limitations": limitations_md,
            "research_gaps": gaps_md,
            "appendix": appendix_md,
        }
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
        completed_iso = datetime.now(timezone.utc).isoformat()
        tokens_used = int(getattr(llm_resp, "input_tokens", 0) or 0) + int(
            getattr(llm_resp, "output_tokens", 0) or 0
        )
        trace = AgentTrace(
            agent_name="Report Writer",
            assigned_task="Synthesize verified claims, confidence assessments, and citations into final report",
            sources_retrieved=len(citations),
            findings_produced=len(verified_claims),
            status="completed",
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            tokens_used=tokens_used,
            contribution_to_report=f"Compiled v{report_payload.get('version', 1)} report with {len(structured_sections)} sections and {len(citations)} validated citations.",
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
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                tokens_used=tokens_used,
                contribution_to_report=trace["contribution_to_report"],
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
                "timestamp": completed_iso,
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
        completed_iso = datetime.now(timezone.utc).isoformat()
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
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Report Writer failed: {exc}")
        return {
            **state,
            "errors": errors,
        }
