from datetime import datetime, timezone
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    update_project_status,
)
from app.agents.state import AgentTrace, ContradictionDetectorOutput, ResearchState
from app.services.llm import get_llm_provider
from app.services.research.evidence import ContradictionAnalyzer

_CONTRADICTION_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Contradiction Detector Agent. "
    "Examine all verified/extracted claims and retrieved sources to detect genuine disagreements "
    "between reliable sources. Do NOT resolve conflicts by guessing one side as right. "
    "Preserve both sides with exact source URLs and explain whether the conflict stems from "
    "different timeframes/dates, scopes/metrics, definitions, or genuine methodological disagreement."
)


async def contradiction_detector_node(state: ResearchState) -> ResearchState:
    """Identify cross-source contradictions and preserve balanced evidence for both sides."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    verified_claims = list(state.get("verified_claims") or [])
    findings = list(state.get("findings") or [])
    sources = list(state.get("sources") or [])

    start = time.perf_counter()
    if project_id:
        update_project_status(project_id, "analyzing")

    if not sources and not verified_claims and not findings:
        duration_ms = int((time.perf_counter() - start) * 1000)
        err_msg = "No accepted sources available for cross-source contradiction detection."
        trace = AgentTrace(
            agent_name="Contradiction Detector",
            assigned_task="Audit verified claims and findings for cross-source disagreements",
            sources_retrieved=0,
            findings_produced=0,
            status="failed",
            errors=[err_msg],
            duration_ms=duration_ms,
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Contradiction Detector",
                responsibility="Detect cross-source conflicts across dates, scopes, definitions, and evidence.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=err_msg,
                errors=[err_msg],
                assigned_task=trace["assigned_task"],
                sources_retrieved=0,
                findings_produced=0,
            )
        return {
            **state,
            "contradictions": [],
            "agent_traces": [*list(state.get("agent_traces") or []), trace],
            "limitations": [*list(state.get("limitations") or []), err_msg],
        }

    claims_text = "\n".join(
        f"- [{c.get('verdict') or c.get('verification_status', 'unknown')}] "
        f"{c.get('claim_text', '')} (url: {c.get('supporting_url', 'none')}, notes: {c.get('notes', '')})"
        for c in verified_claims
    )
    findings_text = "\n".join(
        f"- {f.get('finding_text', '')} (source: {f.get('source_url', 'unknown')})"
        for f in findings[:25]
    )

    prompt = (
        f"Research Query: {query}\n\n"
        f"Total Accepted Sources: {len(sources)}\n\n"
        f"Verified Claims:\n{claims_text or 'None'}\n\n"
        f"Extracted Findings:\n{findings_text or 'None'}"
    )

    analyzer = ContradictionAnalyzer()
    deterministic_conflicts = [c.model_dump() for c in analyzer.detect(verified_claims)]

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=ContradictionDetectorOutput,
            system_instruction=_CONTRADICTION_SYSTEM_INSTRUCTION,
            temperature=0.1,
        )
        parsed = llm_resp.parsed
        llm_conflicts: list[dict[str, Any]] = [
            c.model_dump() for c in (parsed.contradictions if parsed else [])
        ]
        seen_pairs = {
            tuple(sorted((str(c.get("source_a_url", "")), str(c.get("source_b_url", "")))))
            for c in llm_conflicts
        }
        contradictions_payload = list(llm_conflicts)
        for dc in deterministic_conflicts:
            pair = tuple(sorted((str(dc.get("source_a_url", "")), str(dc.get("source_b_url", "")))))
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                contradictions_payload.append(dc)

        duration_ms = int((time.perf_counter() - start) * 1000)
        trace = AgentTrace(
            agent_name="Contradiction Detector",
            assigned_task="Audit verified claims and findings for cross-source disagreements",
            sources_retrieved=len(sources),
            findings_produced=len(contradictions_payload),
            status="completed",
            duration_ms=duration_ms,
        ).model_dump()

        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Contradiction Detector",
                responsibility="Detect cross-source conflicts across dates, scopes, definitions, and evidence.",
                status="completed",
                tasks_completed=len(contradictions_payload),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=len(sources),
                findings_produced=len(contradictions_payload),
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="contradiction_detection",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "agent_name": "Contradiction Detector",
                "message": f"Detected {len(contradictions_payload)} cross-source contradictions.",
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "contradictions": contradictions_payload,
            "agent_traces": traces,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Contradiction Detector",
                responsibility="Detect cross-source conflicts across dates, scopes, definitions, and evidence.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
                errors=[str(exc)],
            )
        limitations = [
            *list(state.get("limitations") or []),
            f"Contradiction Detector encountered an error: {exc}",
        ]
        traces = [
            *list(state.get("agent_traces") or []),
            AgentTrace(
                agent_name="Contradiction Detector",
                assigned_task="Audit cross-source disagreements",
                status="failed",
                errors=[str(exc)],
                duration_ms=duration_ms,
            ).model_dump(),
        ]
        return {
            **state,
            "contradictions": list(state.get("contradictions") or []),
            "agent_traces": traces,
            "limitations": limitations,
        }
