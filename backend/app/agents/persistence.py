from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import SessionLocal, get_engine
from app.models.research import (
    AgentExecution,
    GeneratedReport,
    ResearchFinding,
    ResearchProject,
    ResearchSource,
    ResearchTask,
    SourceEvaluation,
    VerifiedClaim,
)
from app.services.llm.base import LLMResponse
from app.services.llm.usage_tracker import record_usage
from app.services.research.schemas import parse_published_date
from app.services.research.url_utils import extract_domain, normalize_url


def _open_session() -> Session:
    """Open a short-lived SQLAlchemy session bound to the configured engine."""
    if SessionLocal.kw.get("bind") is None:
        factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=get_engine(),
        )
        return factory()
    return SessionLocal()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def update_project_status(
    project_id: str,
    status: str,
    error_message: str | None = None,
    review_iteration_count: int | None = None,
) -> None:
    """Update a research project's lifecycle status in a short-lived transaction."""
    project_uuid = uuid.UUID(project_id)
    db = _open_session()
    try:
        project = db.get(ResearchProject, project_uuid)
        if project is None:
            return
        project.status = status
        if error_message is not None:
            project.error_message = error_message
        if review_iteration_count is not None:
            project.review_iteration_count = review_iteration_count
        if status in {"completed", "failed", "cancelled"}:
            project.completed_at = _utc_now()
        db.commit()
    finally:
        db.close()


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def log_agent_execution(
    project_id: str,
    agent_name: str,
    responsibility: str,
    status: str,
    tasks_completed: int,
    duration_ms: int,
    error_message: str | None = None,
    assigned_task: str | None = None,
    sources_retrieved: int | None = None,
    findings_produced: int | None = None,
    errors: list[str] | None = None,
    started_at_iso: str | None = None,
    completed_at_iso: str | None = None,
    retry_count: int = 0,
    tokens_used: int = 0,
    contribution_to_report: str | None = None,
) -> None:
    """Persist an AgentExecution telemetry row using a short-lived session."""
    project_uuid = uuid.UUID(project_id)
    now = _utc_now()
    started_dt = _parse_iso_dt(started_at_iso) or now
    completed_dt = _parse_iso_dt(completed_at_iso) or now
    db = _open_session()
    try:
        input_summary: dict[str, Any] = {"responsibility": responsibility}
        if assigned_task:
            input_summary["assigned_task"] = assigned_task

        output_summary: dict[str, Any] = {
            "responsibility": responsibility,
            "tasks_completed": max(0, tasks_completed),
            "retry_count": max(0, retry_count),
            "tokens_used": max(0, tokens_used),
        }
        if sources_retrieved is not None:
            output_summary["sources_retrieved"] = max(0, sources_retrieved)
        if findings_produced is not None:
            output_summary["findings_produced"] = max(0, findings_produced)
        if contribution_to_report:
            output_summary["contribution_to_report"] = contribution_to_report
        if errors:
            output_summary["errors"] = list(errors)

        execution = AgentExecution(
            project_id=project_uuid,
            agent_name=agent_name[:64],
            status=status[:32],
            input_summary=input_summary,
            output_summary=output_summary,
            error_message=error_message,
            started_at=started_dt,
            completed_at=completed_dt,
            duration_ms=max(0, duration_ms),
        )
        db.add(execution)
        db.commit()
    finally:
        db.close()


def save_research_tasks(
    project_id: str,
    tasks: list[dict[str, Any]],
) -> list[str]:
    """Persist planned ResearchTask rows and return created task IDs."""
    project_uuid = uuid.UUID(project_id)
    created_ids: list[str] = []
    db = _open_session()
    try:
        for idx, item in enumerate(tasks, start=1):
            raw_queries = [
                str(q).strip()
                for q in (item.get("search_queries") or [])
                if str(q).strip()
            ]
            primary_q = str(item.get("search_query") or "").strip()
            if primary_q and primary_q not in raw_queries:
                raw_queries.insert(0, primary_q)
            task = ResearchTask(
                project_id=project_uuid,
                agent_type=str(
                    item.get("researcher_role")
                    or item.get("agent_focus")
                    or "specialized_researcher"
                )[:64],
                task_description=str(item.get("sub_question") or ""),
                search_queries=raw_queries,
                status="pending",
                priority=idx,
            )
            db.add(task)
            db.flush()
            created_ids.append(str(task.id))
        db.commit()
        return created_ids
    finally:
        db.close()


def update_research_task_statuses(
    project_id: str,
    status_by_task_id: dict[str, str],
) -> None:
    """Update ResearchTask execution statuses ('completed' or 'failed') after worker runs."""
    if not project_id or not status_by_task_id:
        return
    try:
        project_uuid = uuid.UUID(project_id)
    except ValueError:
        return
    now = _utc_now()
    db = _open_session()
    try:
        for raw_tid, new_status in status_by_task_id.items():
            try:
                tid = uuid.UUID(str(raw_tid))
            except ValueError:
                continue
            row = db.scalar(
                select(ResearchTask).where(
                    ResearchTask.id == tid,
                    ResearchTask.project_id == project_uuid,
                )
            )
            if row is None:
                continue
            normalized = "completed" if new_status == "completed" else "failed"
            row.status = normalized
            row.completed_at = now
        db.commit()
    finally:
        db.close()


def save_sources_and_findings(
    project_id: str,
    sources: list[dict[str, Any]],
    findings: list[dict[str, Any]],
) -> None:
    """Persist deduplicated ResearchSource rows and linked ResearchFinding rows."""
    project_uuid = uuid.UUID(project_id)
    db = _open_session()
    try:
        existing_sources = db.scalars(
            select(ResearchSource).where(ResearchSource.project_id == project_uuid)
        ).all()
        source_id_by_norm: dict[str, uuid.UUID] = {
            src.normalized_url: src.id for src in existing_sources
        }

        for src in sources:
            url = str(src.get("url") or "").strip()
            if not url:
                continue
            norm_url = str(
                src.get("canonical_url") or src.get("normalized_url") or normalize_url(url)
            )
            if not norm_url:
                continue
            if norm_url in source_id_by_norm:
                src["id"] = str(source_id_by_norm[norm_url])
                continue

            published_at = parse_published_date(
                src.get("published_at") or src.get("published_date")
            )
            source_row = ResearchSource(
                project_id=project_uuid,
                url=url,
                normalized_url=norm_url,
                canonical_url=norm_url,
                title=src.get("title"),
                domain=str(src.get("domain") or extract_domain(url))[:255],
                published_at=published_at,
                snippet=src.get("snippet"),
                raw_content=src.get("raw_content"),
                source_type=str(src.get("source_type") or "web"),
                source_category=(
                    str(src.get("source_category"))[:32]
                    if src.get("source_category")
                    else None
                ),
                provider=(
                    str(src.get("provider"))[:64] if src.get("provider") else None
                ),
                author=str(src.get("author")) if src.get("author") else None,
                publisher=(
                    str(src.get("publisher"))[:255] if src.get("publisher") else None
                ),
                relevance_score=(
                    float(src["relevance_score"])
                    if src.get("relevance_score") is not None
                    else None
                ),
                credibility_score=(
                    float(src["credibility_score"])
                    if src.get("credibility_score") is not None
                    else None
                ),
                decision_reason=(
                    str(src.get("decision_reason"))
                    if src.get("decision_reason")
                    else None
                ),
                credibility_breakdown=(
                    src.get("credibility")
                    if isinstance(src.get("credibility"), dict)
                    else None
                ),
            )
            db.add(source_row)
            db.flush()
            source_id_by_norm[norm_url] = source_row.id
            src["id"] = str(source_row.id)

        fallback_task_id = db.scalar(
            select(ResearchTask.id)
            .where(ResearchTask.project_id == project_uuid)
            .order_by(ResearchTask.created_at.desc())
        )
        if fallback_task_id is None and findings:
            fallback_task = ResearchTask(
                project_id=project_uuid,
                agent_type="specialized_researcher",
                task_description="Synthesized research evidence extraction",
                search_queries=[],
                status="completed",
                priority=1,
            )
            db.add(fallback_task)
            db.flush()
            fallback_task_id = fallback_task.id

        for item in findings:
            if fallback_task_id is None:
                break
            raw_url = str(item.get("source_url") or "").strip()
            norm_url = normalize_url(raw_url) if raw_url else ""
            source_id = source_id_by_norm.get(norm_url)

            raw_task_id = item.get("task_id")
            try:
                task_uuid = (
                    uuid.UUID(str(raw_task_id))
                    if raw_task_id
                    else fallback_task_id
                )
            except ValueError:
                task_uuid = fallback_task_id

            finding_row = ResearchFinding(
                project_id=project_uuid,
                task_id=task_uuid,
                source_id=source_id,
                agent_name=str(item.get("agent_name") or "Specialized Researchers")[
                    :64
                ],
                category=str(item.get("category") or "general")[:100],
                finding_text=str(item.get("finding_text") or ""),
                confidence_level=str(
                    item.get("confidence_level") or "medium"
                )[:32],
            )
            db.add(finding_row)

        db.commit()
    finally:
        db.close()


def save_source_evaluations(
    project_id: str,
    evaluations: list[dict[str, Any]],
) -> None:
    """Persist accepted and rejected source evaluation audit rows for traceability."""
    if not evaluations:
        return
    project_uuid = uuid.UUID(project_id)
    db = _open_session()
    try:
        existing_rows = db.scalars(
            select(SourceEvaluation).where(SourceEvaluation.project_id == project_uuid)
        ).all()
        seen_keys = {
            (row.canonical_url, row.status, row.decision_reason)
            for row in existing_rows
        }

        for item in evaluations:
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            canonical = str(
                item.get("canonical_url")
                or item.get("normalized_url")
                or normalize_url(url)
            ).strip()
            if not canonical:
                continue
            status_val = str(item.get("status") or "rejected").strip().lower()
            if status_val not in {"accepted", "rejected"}:
                status_val = "rejected"
            decision_reason = str(item.get("decision_reason") or "").strip() or (
                "Accepted by SourceRelevanceEngine."
                if status_val == "accepted"
                else "Rejected by SourceRelevanceEngine."
            )
            dedup_key = (canonical, status_val, decision_reason)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            rel_score = max(0.0, min(1.0, float(item.get("relevance_score") or 0.0)))
            raw_cred = item.get("credibility_score")
            cred_score = (
                max(0.0, min(1.0, float(raw_cred))) if raw_cred is not None else None
            )
            published_at = parse_published_date(
                item.get("published_at") or item.get("published_date")
            )
            cred_breakdown = item.get("credibility")
            if not isinstance(cred_breakdown, dict):
                cred_breakdown = None

            row = SourceEvaluation(
                project_id=project_uuid,
                url=url,
                canonical_url=canonical,
                title=item.get("title"),
                domain=str(item.get("domain") or extract_domain(url))[:255],
                snippet=item.get("snippet"),
                source_category=str(item.get("source_category") or "web")[:32],
                provider=str(item.get("provider") or "web")[:64],
                published_at=published_at,
                author=str(item.get("author")) if item.get("author") else None,
                publisher=(
                    str(item.get("publisher"))[:255] if item.get("publisher") else None
                ),
                status=status_val,
                relevance_score=rel_score,
                credibility_score=cred_score,
                decision_reason=decision_reason,
                credibility_breakdown=cred_breakdown,
            )
            db.add(row)

        db.commit()
    finally:
        db.close()


_ALLOWED_VERIFICATION_STATUSES = frozenset(
    {"supported", "partially_supported", "unsupported", "contradicted"}
)


def _normalize_verdict(verdict: str) -> str:
    cleaned = verdict.strip().lower().replace(" ", "_")
    if cleaned in _ALLOWED_VERIFICATION_STATUSES:
        return cleaned
    if "partial" in cleaned:
        return "partially_supported"
    if "contradict" in cleaned or "refute" in cleaned or "false" in cleaned:
        return "contradicted"
    if "support" in cleaned or "verified" in cleaned or "true" in cleaned:
        return "supported"
    return "unsupported"


def save_verified_claims(
    project_id: str,
    claims: list[dict[str, Any]],
) -> None:
    """Persist VerifiedClaim rows for a research project using a short-lived session."""
    if not claims:
        return
    project_uuid = uuid.UUID(project_id)
    db = _open_session()
    try:
        sources = db.scalars(
            select(ResearchSource).where(ResearchSource.project_id == project_uuid)
        ).all()
        source_id_by_norm = {src.normalized_url: str(src.id) for src in sources}

        for item in claims:
            supporting_url = str(
                item.get("supporting_url") or item.get("source_url") or ""
            ).strip()
            supporting_ids: list[str] = [
                str(sid) for sid in (item.get("supporting_source_ids") or []) if sid
            ]
            if supporting_url:
                matched_id = source_id_by_norm.get(normalize_url(supporting_url))
                if matched_id and matched_id not in supporting_ids:
                    supporting_ids.append(matched_id)

            raw_score = float(item.get("confidence_score") or 0.0)
            clamped_score = max(0.0, min(1.0, raw_score))
            raw_verdict = str(
                item.get("verdict")
                or item.get("verification_label")
                or "unsupported"
            )
            claim_row = VerifiedClaim(
                project_id=project_uuid,
                claim_text=str(item.get("claim_text") or ""),
                verification_status=_normalize_verdict(raw_verdict),
                verification_label=(
                    str(item.get("verification_label"))[:32]
                    if item.get("verification_label")
                    else None
                ),
                claim_key=(
                    str(item.get("claim_id"))[:64] if item.get("claim_id") else None
                ),
                entity=str(item.get("entity"))[:255] if item.get("entity") else None,
                metric_value=(
                    str(item.get("metric_value"))[:128]
                    if item.get("metric_value")
                    else None
                ),
                timeframe=(
                    str(item.get("timeframe"))[:64] if item.get("timeframe") else None
                ),
                source_url=supporting_url or None,
                supporting_passage=(
                    str(item.get("supporting_passage"))
                    if item.get("supporting_passage")
                    else None
                ),
                supporting_source_ids=supporting_ids,
                contradicting_source_ids=[
                    str(cid) for cid in (item.get("contradicting_source_ids") or []) if cid
                ],
                evidence_excerpts=[
                    str(ex) for ex in (item.get("evidence_excerpts") or []) if ex
                ],
                claim_category=(
                    str(item.get("claim_category"))[:64]
                    if item.get("claim_category")
                    else None
                ),
                fact_checker_explanation=(
                    str(item.get("fact_checker_explanation") or item.get("notes") or "") or None
                ),
                contradiction_notes=str(item.get("notes") or "") or None,
                confidence_score=clamped_score,
            )
            db.add(claim_row)

        db.commit()
    finally:
        db.close()


def _build_full_markdown(
    title: str,
    executive_summary: str,
    structured_sections: dict[str, Any],
    citations: list[dict[str, Any]],
) -> str:
    section_titles = [
        ("objectives", "Research Objectives"),
        ("questions", "Research Questions"),
        ("introduction", "Introduction"),
        ("background", "Background"),
        ("methodology", "Methodology"),
        ("findings", "Detailed Findings"),
        ("evidence_based_analysis", "Evidence-Based Analysis"),
        ("data_analysis", "Statistical & Data Analysis"),
        ("comparative_analysis", "Comparative Analysis"),
        ("contradictory_evidence", "Contradictory Findings"),
        ("stakeholder_perspectives", "Stakeholder Perspectives"),
        ("opportunities", "Opportunities"),
        ("challenges", "Risks & Limitations"),
        ("limitations", "Methodological & Evidence Limitations"),
        ("research_gaps", "Research Gaps & Coverage Matrix"),
        ("implications", "Future Implications"),
        ("conclusion", "Final Conclusion & Confidence Assessment"),
        ("appendix", "Appendix"),
    ]
    parts = [
        f"# {title}",
        f"## Executive Summary\n\n{executive_summary}",
    ]
    for key, heading in section_titles:
        body = str(structured_sections.get(key) or "").strip()
        if body:
            parts.append(f"## {heading}\n\n{body}")
    if citations:
        ref_lines = []
        for idx, c in enumerate(citations, start=1):
            pub = str(c.get("published_date") or "")[:10]
            score_100 = c.get("credibility_score_100")
            tier = str(c.get("credibility_tier") or "")
            meta_bits = [b for b in [c.get("domain", ""), f"Published: {pub}" if pub else "", f"Credibility: {score_100}/100 ({tier})".strip() if score_100 is not None else ""] if b]
            ref_lines.append(
                f"{idx}. [{c.get('title') or c.get('url')}]({c.get('url')}) ({' | '.join(meta_bits)})"
            )
        parts.append("## References\n\n" + "\n".join(ref_lines))
    return "\n\n".join(parts)


def save_generated_report(
    project_id: str,
    executive_summary: str,
    structured_sections: dict[str, Any],
    citations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Persist a GeneratedReport row (incrementing version) and mark project completed."""
    project_uuid = uuid.UUID(project_id)
    now = _utc_now()
    db = _open_session()
    try:
        project = db.get(ResearchProject, project_uuid)
        if project is None:
            raise ValueError(f"ResearchProject {project_id} not found.")

        max_version = db.scalar(
            select(func.max(GeneratedReport.version)).where(
                GeneratedReport.project_id == project_uuid
            )
        )
        next_version = int(max_version or 0) + 1
        full_markdown = _build_full_markdown(
            title=project.title,
            executive_summary=executive_summary,
            structured_sections=structured_sections,
            citations=citations,
        )

        report_row = GeneratedReport(
            project_id=project_uuid,
            version=next_version,
            executive_summary=executive_summary,
            full_markdown=full_markdown,
            structured_sections=structured_sections,
            citations=citations,
        )
        db.add(report_row)

        project.status = "completed"
        project.completed_at = now
        project.error_message = None

        db.commit()
        db.refresh(report_row)
        return {
            "id": str(report_row.id),
            "project_id": str(report_row.project_id),
            "title": project.title,
            "version": report_row.version,
            "executive_summary": report_row.executive_summary,
            "structured_sections": report_row.structured_sections,
            "citations": report_row.citations,
            "created_at": report_row.created_at.isoformat(),
        }
    finally:
        db.close()


def update_report_quality_evaluation(
    report_id: str,
    quality_evaluation: dict[str, Any],
) -> None:
    """Persist Phase 5 quality evaluation metadata into GeneratedReport.structured_sections."""
    try:
        report_uuid = uuid.UUID(report_id)
    except ValueError:
        return
    db = _open_session()
    try:
        report_row = db.get(GeneratedReport, report_uuid)
        if report_row is None:
            return
        sections = (
            dict(report_row.structured_sections)
            if isinstance(report_row.structured_sections, dict)
            else {}
        )
        sections["_quality_evaluation"] = quality_evaluation
        report_row.structured_sections = sections
        db.commit()
    finally:
        db.close()


def persist_llm_usage(
    user_id: str,
    llm_response: LLMResponse,
    operation_type: str,
    project_id: str | None = None,
) -> None:
    """Persist LLM token usage in a short-lived database session."""
    if not user_id:
        return
    try:
        user_uuid = uuid.UUID(user_id)
        project_uuid = uuid.UUID(project_id) if project_id else None
    except ValueError:
        return

    db = _open_session()
    try:
        record_usage(
            db=db,
            user_id=user_uuid,
            llm_response=llm_response,
            operation_type=operation_type,
            project_id=project_uuid,
        )
    finally:
        db.close()
