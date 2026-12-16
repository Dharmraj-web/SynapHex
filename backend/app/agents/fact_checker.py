from datetime import datetime, timezone
import time
from typing import Any
import uuid

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_verified_claims,
    update_project_status,
)
from app.agents.state import AgentTrace, FactCheckerOutput, ResearchState
from app.services.llm import get_llm_provider
from app.services.research.evidence import (
    ClaimExtractionEngine,
    CrossSourceVerifier,
    ExtractedClaim,
    map_label_to_db_verdict,
)

_FACT_CHECKER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Fact Checker Agent. "
    "Cross-check factual findings and extracted candidate claims against the collected primary sources. "
    "For each claim, assign verdict as one of: 'supported', 'partially_supported', "
    "'unsupported', or 'contradicted', along with a confidence_score in [0.0, 1.0], "
    "the verbatim supporting_url from the source list (or null if unsupported), and brief notes."
)


def _infer_verification_label(verdict: str, cross_label: str | None = None) -> str:
    if cross_label in {"outdated", "conflicting"}:
        return cross_label
    norm = verdict.strip().lower()
    if norm in {"supported", "verified"}:
        return cross_label if cross_label == "verified" else "verified"
    if norm in {"partially_supported", "partially_verified"}:
        return "partially_verified"
    if norm in {"contradicted", "conflicting"}:
        return "conflicting"
    return "unsupported"


async def fact_checker_node(state: ResearchState) -> ResearchState:
    """Extract atomic claims, verify cross-source support, and record traceable claims."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    findings = list(state.get("findings") or [])
    sources = list(state.get("sources") or [])

    start = time.perf_counter()
    if project_id:
        update_project_status(project_id, "analyzing")

    extractor = ClaimExtractionEngine()
    verifier = CrossSourceVerifier()
    extracted_claims = extractor.extract_from_sources(sources)

    sources_block = "\n".join(
        f"- [{src.get('id', 'src')}] {src.get('title', 'Untitled')} | URL: {src.get('url', '')} | "
        f"Category: {src.get('source_category', 'web')} | "
        f"Credibility: {src.get('credibility_score', 'n/a')} | "
        f"Snippet: {src.get('snippet', '')}"
        for src in sources
    )
    findings_block = "\n".join(
        f"- [{item.get('category', 'general')}] {item.get('finding_text', '')} (claimed URL: {item.get('source_url', '')})"
        for item in findings
    )
    extracted_block = "\n".join(
        f"- ({c.entity or 'entity'} | {c.metric_value or 'metric'} | {c.timeframe or 'n/a'}) "
        f"{c.claim_text} [source: {c.source_url}]"
        for c in extracted_claims[:20]
    )

    prompt = (
        f"Research Query: {query}\n\n"
        f"Collected Sources ({len(sources)}):\n{sources_block or 'None'}\n\n"
        f"Extracted Candidate Claims ({len(extracted_claims)}):\n{extracted_block or 'None'}\n\n"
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
        raw_llm_claims = list(parsed.verified_claims if parsed else [])

        # Cross-verify extracted claims and LLM claims against accepted sources
        source_id_by_url = {
            str(src.get("url") or "").strip(): str(src.get("id") or f"src-{idx + 1}")
            for idx, src in enumerate(sources)
            if src.get("url")
        }

        claims_to_cross_verify = [
            ExtractedClaim(
                claim_text=c.claim_text,
                source_url=str(c.supporting_url or ""),
                supporting_passage=c.notes or c.claim_text,
            )
            for c in raw_llm_claims
        ]
        cross_records = verifier.verify_claims(claims_to_cross_verify, sources, query=query)

        extracted_by_url: dict[str, ExtractedClaim] = {}
        for ec in extracted_claims:
            extracted_by_url.setdefault(ec.source_url, ec)

        claims_payload: list[dict[str, Any]] = []
        for idx, llm_claim in enumerate(raw_llm_claims):
            cross = cross_records[idx] if idx < len(cross_records) else None
            matched_ec = extracted_by_url.get(str(llm_claim.supporting_url or ""))
            claim_dict = llm_claim.model_dump()
            claim_id = cross.claim_id if cross else str(uuid.uuid4())
            supp_url = str(llm_claim.supporting_url or (matched_ec.source_url if matched_ec else "") or "")
            supp_ids = list(cross.supporting_source_ids) if cross else []
            if supp_url and supp_url in source_id_by_url and source_id_by_url[supp_url] not in supp_ids:
                supp_ids.append(source_id_by_url[supp_url])

            verdict_val = str(claim_dict.get("verdict") or "unsupported")
            v_label = _infer_verification_label(
                verdict_val,
                cross.verification_label if cross else None,
            )
            claim_dict.update(
                {
                    "claim_id": claim_id,
                    "entity": (cross.entity if cross and cross.entity else (matched_ec.entity if matched_ec else "")),
                    "metric_value": (
                        cross.metric_value
                        if cross and cross.metric_value
                        else (matched_ec.metric_value if matched_ec else "")
                    ),
                    "timeframe": (
                        cross.timeframe
                        if cross and cross.timeframe
                        else (matched_ec.timeframe if matched_ec else "")
                    ),
                    "source_url": supp_url,
                    "supporting_passage": (
                        matched_ec.supporting_passage
                        if matched_ec
                        else (cross.supporting_passage if cross else llm_claim.notes)
                    ),
                    "verification_label": v_label,
                    "verdict": map_label_to_db_verdict(v_label) if v_label in {"conflicting", "outdated"} else verdict_val,
                    "supporting_source_ids": supp_ids,
                }
            )
            claims_payload.append(claim_dict)

        # Fallback if LLM returned no claims but deterministic extraction found claims
        if not claims_payload and extracted_claims:
            for rec in verifier.verify_claims(extracted_claims, sources, query=query):
                claims_payload.append(rec.model_dump())

        if project_id and claims_payload:
            save_verified_claims(project_id, claims_payload)

        duration_ms = int((time.perf_counter() - start) * 1000)
        trace = AgentTrace(
            agent_name="Fact Checker",
            assigned_task="Extract atomic claims and verify cross-source support",
            sources_retrieved=len(sources),
            findings_produced=len(claims_payload),
            status="completed",
            duration_ms=duration_ms,
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Fact Checker",
                responsibility="Cross-check findings against collected sources and score claim support.",
                status="completed",
                tasks_completed=len(claims_payload),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=len(sources),
                findings_produced=len(claims_payload),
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
                "message": (
                    f"Extracted {len(extracted_claims)} candidate claims and verified "
                    f"{len(claims_payload)} claims against retrieved sources."
                ),
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "verified_claims": claims_payload,
            "agent_traces": traces,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        # Deterministic fallback verification on LLM failure
        fallback_claims = [
            rec.model_dump()
            for rec in verifier.verify_claims(extracted_claims, sources, query=query)
        ]
        if project_id:
            if fallback_claims:
                save_verified_claims(project_id, fallback_claims)
            log_agent_execution(
                project_id=project_id,
                agent_name="Fact Checker",
                responsibility="Cross-check findings against collected sources and score claim support.",
                status="completed" if fallback_claims else "failed",
                tasks_completed=len(fallback_claims),
                duration_ms=duration_ms,
                error_message=str(exc),
                errors=[str(exc)],
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Fact Checker failed: {exc}")
        limitations = [*list(state.get("limitations") or []), f"Fact Checker limitation: {exc}"]
        traces = [
            *list(state.get("agent_traces") or []),
            AgentTrace(
                agent_name="Fact Checker",
                assigned_task="Cross-check findings",
                sources_retrieved=len(sources),
                findings_produced=len(fallback_claims),
                status="completed" if fallback_claims else "failed",
                errors=[str(exc)],
                duration_ms=duration_ms,
            ).model_dump(),
        ]
        return {
            **state,
            "verified_claims": fallback_claims or list(state.get("verified_claims") or []),
            "agent_traces": traces,
            "limitations": limitations,
            "errors": errors,
        }
