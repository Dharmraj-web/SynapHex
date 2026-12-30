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
    _strip_sandbox_tags,
    classify_statement_type,
    map_label_to_db_verdict,
)
from app.services.research.url_utils import normalize_url

_FACT_CHECKER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Independent Fact Checker Agent. "
    "Do NOT blindly trust Researcher conclusions. Independently check each important claim against "
    "the verbatim retrieved source passages:\n"
    "1. Verify whether the cited source actually supports the claim.\n"
    "2. Check numerical accuracy, sample sizes, dates, and scope.\n"
    "3. Flag misleading generalizations or missing context.\n"
    "4. Search for contradicting sources among the collected evidence.\n"
    "5. Assign verdict as 'supported', 'partially_supported', 'unsupported', or 'contradicted', "
    "statement_type as 'fact', 'interpretation', or 'hypothesis', "
    "with claim_category, supporting_url (verbatim from sources or null), confidence_score [0.0-1.0], "
    "evidence_excerpts, and fact_checker_explanation."
)


def _infer_verification_label(
    verdict: str,
    cross_label: str | None = None,
    independent_count: int = 0,
    has_accepted_source: bool = True,
) -> str:
    if not has_accepted_source and cross_label == "unsupported":
        return "unsupported"
    if cross_label in {"outdated", "conflicting"}:
        return cross_label
    norm = verdict.strip().lower()
    if norm in {"contradicted", "conflicting"}:
        return "conflicting"
    if norm in {"unsupported", "unverified"}:
        return "unsupported"
    if norm in {"supported", "verified"}:
        if cross_label == "verified" or independent_count >= 2:
            return "verified"
        if cross_label == "partially_verified" or independent_count == 1:
            return "partially_verified"
        return "verified" if has_accepted_source else "unsupported"
    if norm in {"partially_supported", "partially_verified"}:
        return "partially_verified"
    return "unsupported"


async def fact_checker_node(state: ResearchState) -> ResearchState:
    """Extract atomic claims, independently cross-verify sources, and record traceable claims."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    findings = list(state.get("findings") or [])
    sources = list(state.get("sources") or [])

    started_iso = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    if project_id:
        update_project_status(project_id, "analyzing")

    if not sources:
        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        err_msg = "No accepted sources available for independent claim verification."
        trace = AgentTrace(
            agent_name="Fact Checker",
            assigned_task="Independently verify claims against primary sources and enforce evidence thresholds",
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
                agent_name="Fact Checker",
                responsibility="Cross-check findings against collected sources and score claim support.",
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
            "verified_claims": [],
            "agent_traces": [*list(state.get("agent_traces") or []), trace],
            "limitations": [*list(state.get("limitations") or []), err_msg],
            "errors": [*list(state.get("errors") or []), err_msg],
        }

    extractor = ClaimExtractionEngine()
    verifier = CrossSourceVerifier()
    extracted_claims = extractor.extract_from_sources(sources)

    sources_block = "\n\n".join(
        f"- [{src.get('id', f'src-{idx+1}')}] {src.get('title', 'Untitled')} | URL: {src.get('url', '')}\n"
        f"  Category: {src.get('source_category', 'web')} | Published: {src.get('published_date') or src.get('published_at') or 'Unavailable'} | "
        f"Credibility: {src.get('credibility_score_100', src.get('credibility_score', 'n/a'))}\n"
        f"  Content: {_strip_sandbox_tags(str(src.get('raw_content') or src.get('content') or src.get('snippet') or ''))[:1200]}"
        for idx, src in enumerate(sources)
    )
    findings_block = "\n".join(
        f"- [{item.get('category', 'general')}] {item.get('finding_text', '')} (claimed URL: {item.get('source_url', '')})"
        for item in findings
    )
    extracted_block = "\n".join(
        f"- ({c.entity or 'entity'} | {c.metric_value or 'metric'} | {c.timeframe or 'n/a'}) "
        f"{c.claim_text} [source: {c.source_url}]"
        for c in extracted_claims[:24]
    )

    prompt = (
        f"Research Query: {query}\n\n"
        f"Collected Sources ({len(sources)}):\n{sources_block or 'None'}\n\n"
        f"Extracted Candidate Claims ({len(extracted_claims)}):\n{extracted_block or 'None'}\n\n"
        f"Researcher Findings to Independently Audit ({len(findings)}):\n{findings_block or 'None'}"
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

        source_id_by_url: dict[str, str] = {}
        source_id_by_norm: dict[str, str] = {}
        for idx, src in enumerate(sources):
            raw_url = str(src.get("url") or "").strip()
            if not raw_url:
                continue
            sid = str(src.get("id") or f"src-{idx + 1}")
            source_id_by_url[raw_url] = sid
            source_id_by_norm[normalize_url(raw_url)] = sid

        claims_to_cross_verify = [
            ExtractedClaim(
                claim_id=str(getattr(c, "claim_id", "") or uuid.uuid4()),
                claim_text=c.claim_text,
                claim_category=str(getattr(c, "claim_category", "general") or "general"),
                source_url=str(c.supporting_url or ""),
                supporting_passage=c.notes or c.fact_checker_explanation or c.claim_text,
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
            llm_url = str(llm_claim.supporting_url or "").strip()
            norm_llm_url = normalize_url(llm_url) if llm_url else ""
            url_is_accepted = bool(norm_llm_url and norm_llm_url in source_id_by_norm)

            matched_ec = extracted_by_url.get(llm_url) if url_is_accepted else None
            claim_dict = llm_claim.model_dump()
            claim_id = cross.claim_id if cross else str(claim_dict.get("claim_id") or uuid.uuid4())

            supp_url = llm_url if url_is_accepted else (cross.supporting_url if cross and cross.supporting_source_ids else "")
            supp_ids = list(cross.supporting_source_ids) if cross else []
            if url_is_accepted:
                matched_sid = source_id_by_norm[norm_llm_url]
                if matched_sid not in supp_ids:
                    supp_ids.append(matched_sid)

            contradicting_ids = list(
                dict.fromkeys(
                    [
                        *(cross.contradicting_source_ids if cross else []),
                        *(list(getattr(llm_claim, "contradicting_source_ids", []) or [])),
                    ]
                )
            )
            indep_count = max(
                cross.independent_source_count if cross else 0,
                1 if url_is_accepted else 0,
            )
            verdict_val = str(claim_dict.get("verdict") or "unsupported")
            v_label = _infer_verification_label(
                verdict_val,
                cross.verification_label if cross else None,
                independent_count=indep_count,
                has_accepted_source=bool(supp_ids),
            )
            explanation = (
                str(getattr(llm_claim, "fact_checker_explanation", "") or "").strip()
                or str(llm_claim.notes or "").strip()
                or (cross.notes if cross else "")
            )
            if v_label == "partially_verified" and cross and cross.notes and "single" in cross.notes.lower():
                if "single" not in explanation.lower() and "independent" not in explanation.lower():
                    explanation = f"{explanation} ({cross.notes})".strip()
            if not supp_ids and v_label != "conflicting":
                v_label = "unsupported"
                explanation = "Cited URL is missing or not among accepted sources; claim marked unverified."

            excerpts = list(
                dict.fromkeys(
                    [
                        *(list(getattr(llm_claim, "evidence_excerpts", []) or [])),
                        *(cross.evidence_excerpts if cross else []),
                    ]
                )
            )[:4]

            claim_dict.update(
                {
                    "claim_id": claim_id,
                    "claim_category": str(getattr(llm_claim, "claim_category", "") or (cross.claim_category if cross else "general")),
                    "statement_type": (
                        getattr(llm_claim, "statement_type", None)
                        or (cross.statement_type if cross else classify_statement_type(llm_claim.claim_text))
                    ),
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
                    "supporting_url": supp_url or None,
                    "supporting_passage": (
                        matched_ec.supporting_passage
                        if matched_ec
                        else (cross.supporting_passage if cross else (excerpts[0] if excerpts else llm_claim.notes))
                    ),
                    "evidence_excerpts": excerpts,
                    "verification_label": v_label,
                    "verdict": map_label_to_db_verdict(v_label),
                    "supporting_source_ids": supp_ids,
                    "contradicting_source_ids": contradicting_ids,
                    "independent_source_count": indep_count,
                    "notes": explanation,
                    "fact_checker_explanation": explanation,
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
        completed_iso = datetime.now(timezone.utc).isoformat()
        tokens_used = int(getattr(llm_resp, "input_tokens", 0) or 0) + int(
            getattr(llm_resp, "output_tokens", 0) or 0
        )
        trace = AgentTrace(
            agent_name="Fact Checker",
            assigned_task="Independently verify claims against primary sources and enforce evidence thresholds",
            sources_retrieved=len(sources),
            findings_produced=len(claims_payload),
            status="completed",
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            tokens_used=tokens_used,
            contribution_to_report=f"Verified {len(claims_payload)} atomic claims with independent-origin tracking.",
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
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                tokens_used=tokens_used,
                contribution_to_report=trace["contribution_to_report"],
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
                "timestamp": completed_iso,
                "agent_name": "Fact Checker",
                "message": (
                    f"Extracted {len(extracted_claims)} candidate claims and audited "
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
        completed_iso = datetime.now(timezone.utc).isoformat()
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
                status="degraded" if fallback_claims else "failed",
                tasks_completed=len(fallback_claims),
                duration_ms=duration_ms,
                error_message=str(exc),
                errors=[str(exc)],
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                retry_count=1,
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
                status="degraded" if fallback_claims else "failed",
                errors=[str(exc)],
                duration_ms=duration_ms,
                start_time=started_iso,
                completion_time=completed_iso,
                retry_count=1,
            ).model_dump(),
        ]
        return {
            **state,
            "verified_claims": fallback_claims or list(state.get("verified_claims") or []),
            "agent_traces": traces,
            "limitations": limitations,
            "errors": errors,
        }
