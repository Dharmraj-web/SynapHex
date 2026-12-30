from datetime import datetime, timezone
import re
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    update_project_status,
)
from app.agents.state import AgentTrace, AnalystOutput, ResearchState
from app.services.llm import get_llm_provider
from app.services.research.evidence import _strip_sandbox_tags

_ANALYST_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Quantitative & Data Analyst Agent. "
    "Analyze the retrieved sources and findings to:\n"
    "1. Extract real numerical findings (metrics, percentages, times, costs) into numerical_findings.\n"
    "2. Identify sample sizes / participants and experimental conditions.\n"
    "3. Compare results across studies and calculate relevant differences/deltas ONLY from observed numbers.\n"
    "4. Identify statistical outliers and methodological limitations.\n"
    "5. Generate a Markdown comparison table (comparison_table_markdown) when numerical studies exist.\n"
    "CRITICAL RULE: NEVER invent or extrapolate missing numbers. Use 'Unavailable' for missing sample sizes "
    "or conditions. If reliable quantitative data is unavailable across the sources, set "
    "insufficient_quantitative_evidence=true and state verbatim in data_analysis: "
    "'Insufficient quantitative evidence was available.'"
)

_QUANT_SIGNAL_RE = re.compile(
    r"(\b\d+(?:\.\d+)?\s*(?:%|percent)\b|\$\s?\d+|\b\d+(?:\.\d+)?\s*(?:x|times|fold|hours?|minutes?|ms|days?|weeks?|participants|developers|engineers|users|tasks|bugs|prs?)\b)",
    re.IGNORECASE,
)


def _format_comparison_table(numerical_findings: list[dict[str, Any]]) -> str:
    if not numerical_findings:
        return ""
    lines = [
        "| Study / Source | Participants / Sample | Condition / Tool | Metric & Result | Limitations |",
        "|---|---:|---|---|---|",
    ]
    for item in numerical_findings:
        study = str(item.get("study_or_source") or "Source").replace("|", "/")
        sample = str(item.get("participants_or_sample_size") or "Unavailable").replace("|", "/")
        cond = str(item.get("experimental_condition") or "Not specified").replace("|", "/")
        metric = str(item.get("metric_name") or "").replace("|", "/")
        result = str(item.get("numerical_result") or "").replace("|", "/")
        res_cell = f"{metric}: {result}".strip(": ")
        lims = str(item.get("limitations") or "None reported").replace("|", "/")
        lines.append(f"| {study} | {sample} | {cond} | {res_cell} | {lims} |")
    return "\n".join(lines)


async def analyst_node(state: ResearchState) -> ResearchState:
    """Extract statistical metrics, compare studies, and synthesize quantitative/qualitative insights."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    findings = list(state.get("findings") or [])
    sources = list(state.get("sources") or [])

    started_iso = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    if project_id:
        update_project_status(project_id, "analyzing")

    if not sources and not findings:
        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        err_msg = "No retrieved sources or findings available for statistical analysis."
        trace = AgentTrace(
            agent_name="Data Analyst",
            assigned_task="Extract statistical metrics, compare studies, and synthesize trends/challenges",
            sources_retrieved=0,
            findings_produced=0,
            status="failed",
            errors=[err_msg],
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            contribution_to_report=err_msg,
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Data Analyst",
                responsibility="Extract numerical findings, compare studies, and synthesize statistical analysis.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=err_msg,
                errors=[err_msg],
                assigned_task=trace["assigned_task"],
                sources_retrieved=0,
                findings_produced=0,
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
            )
        return {
            **state,
            "analysis": {
                "key_trends": [],
                "data_analysis": "Insufficient quantitative evidence was available.",
                "opportunities": [],
                "challenges": [],
                "numerical_findings": [],
                "comparison_table_markdown": "",
                "outliers": [],
                "statistical_limitations": [err_msg],
                "insufficient_quantitative_evidence": True,
            },
            "agent_traces": [*list(state.get("agent_traces") or []), trace],
            "limitations": [*list(state.get("limitations") or []), err_msg],
            "errors": [*list(state.get("errors") or []), err_msg],
        }

    findings_text = "\n".join(
        f"- [{item.get('category', 'general')}] ({item.get('confidence_level', 'medium')}) "
        f"{item.get('finding_text', '')} "
        f"(stats: {', '.join(item.get('statistics') or []) or 'none'}; source: {item.get('source_url', 'unknown')})"
        for item in findings
    )
    sources_text = "\n".join(
        f"- {src.get('title', 'Untitled')} ({src.get('url', '')}): "
        f"{_strip_sandbox_tags(str(src.get('raw_content') or src.get('content') or src.get('snippet') or ''))[:900]}"
        for src in sources[:12]
    )

    has_raw_quant = bool(
        _QUANT_SIGNAL_RE.search(findings_text) or _QUANT_SIGNAL_RE.search(sources_text)
    )

    prompt = (
        f"Research Query: {query}\n\n"
        f"Extracted Findings ({len(findings)} items):\n"
        f"{findings_text or 'No findings supplied.'}\n\n"
        f"Primary Source Excerpts ({len(sources)} sources):\n"
        f"{sources_text or 'No source excerpts supplied.'}"
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=AnalystOutput,
            system_instruction=_ANALYST_SYSTEM_INSTRUCTION,
            temperature=0.1,
        )
        parsed = llm_resp.parsed
        analysis_dict = parsed.model_dump() if parsed else {
            "key_trends": [],
            "data_analysis": "Insufficient quantitative evidence was available.",
            "opportunities": [],
            "challenges": [],
            "numerical_findings": [],
            "comparison_table_markdown": "",
            "outliers": [],
            "statistical_limitations": ["No structured analyst output produced."],
            "insufficient_quantitative_evidence": True,
        }

        num_findings = list(analysis_dict.get("numerical_findings") or [])
        if not has_raw_quant or not num_findings:
            if not num_findings:
                analysis_dict["insufficient_quantitative_evidence"] = True
                if "Insufficient quantitative evidence was available." not in str(
                    analysis_dict.get("data_analysis") or ""
                ):
                    existing_da = str(analysis_dict.get("data_analysis") or "").strip()
                    analysis_dict["data_analysis"] = (
                        f"Insufficient quantitative evidence was available. {existing_da}".strip()
                    )
        elif not str(analysis_dict.get("comparison_table_markdown") or "").strip():
            analysis_dict["comparison_table_markdown"] = _format_comparison_table(num_findings)

        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        tokens_used = int(getattr(llm_resp, "input_tokens", 0) or 0) + int(
            getattr(llm_resp, "output_tokens", 0) or 0
        )
        trace = AgentTrace(
            agent_name="Data Analyst",
            assigned_task="Extract statistical metrics, compare studies, and synthesize trends/challenges",
            sources_retrieved=len(sources),
            findings_produced=len(num_findings) or len(findings),
            status="completed",
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            tokens_used=tokens_used,
            contribution_to_report=(
                f"Extracted {len(num_findings)} numerical finding(s), "
                f"{len(analysis_dict.get('key_trends') or [])} trend(s), and comparative table."
            ),
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Data Analyst",
                responsibility="Extract numerical findings, compare studies, and synthesize statistical analysis.",
                status="completed",
                tasks_completed=len(findings),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=trace["sources_retrieved"],
                findings_produced=trace["findings_produced"],
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                tokens_used=tokens_used,
                contribution_to_report=trace["contribution_to_report"],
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
                "timestamp": completed_iso,
                "agent_name": "Data Analyst",
                "message": (
                    f"Extracted {len(num_findings)} quantitative metrics and synthesized trends."
                    if num_findings
                    else "Completed analysis (flagged insufficient quantitative evidence)."
                ),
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
        completed_iso = datetime.now(timezone.utc).isoformat()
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
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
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
                start_time=started_iso,
                completion_time=completed_iso,
            ).model_dump(),
        ]
        return {
            **state,
            "analysis": {
                "key_trends": [],
                "data_analysis": "Insufficient quantitative evidence was available.",
                "opportunities": [],
                "challenges": [],
                "numerical_findings": [],
                "comparison_table_markdown": "",
                "outliers": [],
                "statistical_limitations": [f"Analyst failure: {exc}"],
                "insufficient_quantitative_evidence": True,
            },
            "agent_traces": traces,
            "limitations": limitations,
            "errors": errors,
        }
