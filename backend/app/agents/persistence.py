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
    VerifiedClaim,
)
from app.services.llm.base import LLMResponse
from app.services.llm.usage_tracker import record_usage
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
        if status in {"completed", "failed"}:
            project.completed_at = _utc_now()
        db.commit()
    finally:
        db.close()


def log_agent_execution(
    project_id: str,
    agent_name: str,
    responsibility: str,
    status: str,
    tasks_completed: int,
    duration_ms: int,
    error_message: str | None = None,
) -> None:
    """Persist an AgentExecution telemetry row using a short-lived session."""
    project_uuid = uuid.UUID(project_id)
    now = _utc_now()
    db = _open_session()
    try:
        execution = AgentExecution(
            project_id=project_uuid,
            agent_name=agent_name[:64],
            status=status[:32],
            input_summary={"responsibility": responsibility},
            output_summary={
                "responsibility": responsibility,
                "tasks_completed": max(0, tasks_completed),
            },
            error_message=error_message,
            started_at=now,
            completed_at=now,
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
            search_query = str(item.get("search_query") or "").strip()
            task = ResearchTask(
                project_id=project_uuid,
                agent_type=str(
                    item.get("agent_focus") or "specialized_researcher"
                )[:64],
                task_description=str(item.get("sub_question") or ""),
                search_queries=[search_query] if search_query else [],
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
            norm_url = str(src.get("normalized_url") or normalize_url(url))
            if not norm_url:
                continue
            if norm_url in source_id_by_norm:
                src["id"] = str(source_id_by_norm[norm_url])
                continue

            source_row = ResearchSource(
                project_id=project_uuid,
                url=url,
                normalized_url=norm_url,
                title=src.get("title"),
                domain=str(src.get("domain") or extract_domain(url))[:255],
                snippet=src.get("snippet"),
                raw_content=src.get("raw_content"),
                source_type=str(src.get("source_type") or "web"),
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
            supporting_url = str(item.get("supporting_url") or "").strip()
            supporting_ids: list[str] = []
            if supporting_url:
                matched_id = source_id_by_norm.get(normalize_url(supporting_url))
                if matched_id:
                    supporting_ids.append(matched_id)

            raw_score = float(item.get("confidence_score") or 0.0)
            clamped_score = max(0.0, min(1.0, raw_score))
            claim_row = VerifiedClaim(
                project_id=project_uuid,
                claim_text=str(item.get("claim_text") or ""),
                verification_status=_normalize_verdict(
                    str(item.get("verdict") or "unsupported")
                ),
                supporting_source_ids=supporting_ids,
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
        ("introduction", "Introduction"),
        ("methodology", "Methodology"),
        ("findings", "Research Findings"),
        ("data_analysis", "Data Analysis"),
        ("opportunities", "Opportunities"),
        ("challenges", "Challenges"),
        ("conclusion", "Conclusion"),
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
        refs = "\n".join(
            f"{idx + 1}. [{c.get('title') or c.get('url')}]({c.get('url')}) ({c.get('domain', '')})"
            for idx, c in enumerate(citations)
        )
        parts.append(f"## References\n\n{refs}")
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
