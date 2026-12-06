import asyncio
import json
import time
from typing import Any
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import StreamingResponse
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.graph import run_research_pipeline
from app.api.deps import get_current_user
from app.core.database import SessionLocal, get_db, get_engine
from app.core.security import decode_access_token
from app.models.research import (
    AgentExecution,
    GeneratedReport,
    ResearchFinding,
    ResearchProject,
    ResearchSource,
)
from app.models.user import User
from app.schemas.project import (
    AgentExecutionResponse,
    GeneratedReportResponse,
    ProjectCreate,
    ProjectResponse,
    ProjectRunResponse,
    ReportCitationResponse,
    ResearchSourceResponse,
)
from app.services.export import render_report_pdf

router = APIRouter()


def _open_short_session() -> Session:
    if SessionLocal.kw.get("bind") is None:
        factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=get_engine(),
        )
        return factory()
    return SessionLocal()


def _derive_title(query: str, max_length: int = 80) -> str:
    """Derive a clean short project title from the research query."""
    collapsed = " ".join(query.split())
    if len(collapsed) <= max_length:
        return collapsed
    return collapsed[: max_length - 3].rstrip() + "..."


def _get_user_project_or_404(
    db: Session,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ResearchProject:
    project = db.scalar(
        select(ResearchProject).where(
            ResearchProject.id == project_id,
            ResearchProject.user_id == user_id,
        )
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research project not found.",
        )
    return project


def _serialize_execution(row: AgentExecution) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "agent_name": row.agent_name,
        "responsibility": str(
            (row.output_summary or {}).get("responsibility")
            or (row.input_summary or {}).get("responsibility")
            or ""
        ),
        "status": row.status,
        "tasks_completed": int(
            (row.output_summary or {}).get("tasks_completed") or 0
        ),
        "error_message": row.error_message,
        "duration_ms": row.duration_ms,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }


def _serialize_source(row: ResearchSource) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "url": row.url,
        "title": row.title or row.url,
        "domain": row.domain or "",
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "snippet": row.snippet or "",
        "source_type": row.source_type,
    }


def _serialize_finding(row: ResearchFinding) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "agent_name": row.agent_name,
        "category": row.category,
        "finding_text": row.finding_text,
        "confidence_level": row.confidence_level,
        "source_id": str(row.source_id) if row.source_id else None,
    }


def _resolve_stream_user(
    request: Request,
    token: str | None,
    db: Session,
) -> User:
    raw_token = (token or "").strip()
    if not raw_token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:].strip()

    unauthorized_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not raw_token:
        raise unauthorized_exc

    try:
        payload = decode_access_token(raw_token)
    except jwt.InvalidTokenError as exc:
        raise unauthorized_exc from exc

    subject = payload.get("sub")
    if not isinstance(subject, str):
        raise unauthorized_exc

    try:
        user_id = uuid.UUID(subject)
    except ValueError as exc:
        raise unauthorized_exc from exc

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise unauthorized_exc
    return user


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_project(
    payload: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResearchProject:
    """Create a new user-scoped research project."""
    resolved_title = payload.title or _derive_title(payload.query)
    project = ResearchProject(
        user_id=current_user.id,
        title=resolved_title,
        query=payload.query,
        status="pending",
        config=payload.config,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ResearchProject]:
    """List all research projects owned by the authenticated user."""
    projects = db.scalars(
        select(ResearchProject)
        .where(ResearchProject.user_id == current_user.id)
        .order_by(ResearchProject.created_at.desc())
    ).all()
    return list(projects)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResearchProject:
    """Retrieve a single research project owned by the authenticated user."""
    return _get_user_project_or_404(db, project_id, current_user.id)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a research project owned by the authenticated user."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    db.delete(project)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{project_id}/run",
    response_model=ProjectRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def run_project(
    project_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectRunResponse:
    """Schedule the autonomous multi-agent LangGraph pipeline for a project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    background_tasks.add_task(
        run_research_pipeline,
        str(project.id),
        str(current_user.id),
        project.query,
        project.config,
    )
    return ProjectRunResponse(project_id=str(project.id), status="started")


@router.get(
    "/{project_id}/executions",
    response_model=list[AgentExecutionResponse],
)
def list_project_executions(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AgentExecutionResponse]:
    """List agent execution telemetry rows for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    rows = db.scalars(
        select(AgentExecution)
        .where(AgentExecution.project_id == project.id)
        .order_by(AgentExecution.started_at.asc())
    ).all()

    return [AgentExecutionResponse(**_serialize_execution(row)) for row in rows]


@router.get(
    "/{project_id}/sources",
    response_model=list[ResearchSourceResponse],
)
def list_project_sources(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ResearchSourceResponse]:
    """List collected research sources for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    rows = db.scalars(
        select(ResearchSource)
        .where(ResearchSource.project_id == project.id)
        .order_by(ResearchSource.retrieved_at.asc())
    ).all()

    return [ResearchSourceResponse(**_serialize_source(row)) for row in rows]


@router.get(
    "/{project_id}/report",
    response_model=GeneratedReportResponse,
)
def get_project_report(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GeneratedReportResponse:
    """Return the latest generated report for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    report = db.scalar(
        select(GeneratedReport)
        .where(GeneratedReport.project_id == project.id)
        .order_by(GeneratedReport.version.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated report not found for this project.",
        )

    sections = (
        report.structured_sections
        if isinstance(report.structured_sections, dict)
        else {}
    )
    citations = [
        ReportCitationResponse(
            id=str(item.get("id") or f"src-{idx + 1}"),
            title=str(item.get("title") or item.get("url") or f"Source {idx + 1}"),
            url=str(item.get("url") or ""),
            domain=str(item.get("domain") or ""),
        )
        for idx, item in enumerate(report.citations or [])
        if isinstance(item, dict)
    ]

    return GeneratedReportResponse(
        id=str(report.id),
        project_id=str(report.project_id),
        title=project.title,
        version=report.version,
        executive_summary=report.executive_summary,
        structured_sections=sections,
        citations=citations,
        created_at=report.created_at,
    )


@router.get("/{project_id}/report/pdf")
def export_project_report_pdf(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Render and download the latest generated report as a PDF document."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    report = db.scalar(
        select(GeneratedReport)
        .where(GeneratedReport.project_id == project.id)
        .order_by(GeneratedReport.version.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated report not found for this project.",
        )

    pdf_bytes = render_report_pdf(project.title, report)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="synaphex-report-{project_id}.pdf"'
        },
    )


@router.get("/{project_id}/stream")
async def stream_project_events(
    project_id: uuid.UUID,
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream real-time project, agent, source, and finding updates over SSE."""
    user = _resolve_stream_user(request, token, db)
    _get_user_project_or_404(db, project_id, user.id)

    async def event_generator():
        last_signature: str | None = None
        last_emit = 0.0

        try:
            while True:
                if await request.is_disconnected():
                    break

                session = _open_short_session()
                try:
                    project = session.scalar(
                        select(ResearchProject).where(
                            ResearchProject.id == project_id,
                            ResearchProject.user_id == user.id,
                        )
                    )
                    if project is None:
                        break

                    exec_rows = session.scalars(
                        select(AgentExecution)
                        .where(AgentExecution.project_id == project.id)
                        .order_by(AgentExecution.started_at.asc())
                    ).all()
                    src_rows = session.scalars(
                        select(ResearchSource)
                        .where(ResearchSource.project_id == project.id)
                        .order_by(ResearchSource.retrieved_at.asc())
                    ).all()
                    finding_rows = session.scalars(
                        select(ResearchFinding)
                        .where(ResearchFinding.project_id == project.id)
                        .order_by(ResearchFinding.created_at.asc())
                    ).all()

                    executions = [_serialize_execution(r) for r in exec_rows]
                    sources = [_serialize_source(r) for r in src_rows]
                    findings = [_serialize_finding(r) for r in finding_rows]
                    project_status = project.status
                    error_message = project.error_message
                finally:
                    session.close()

                payload: dict[str, Any] = {
                    "type": "snapshot",
                    "status": project_status,
                    "error_message": error_message,
                    "executions": executions,
                    "sources": sources,
                    "findings": findings,
                }
                signature = json.dumps(payload, sort_keys=True)
                now = time.monotonic()

                if signature != last_signature:
                    last_signature = signature
                    last_emit = now
                    yield f"data: {signature}\n\n"
                elif now - last_emit >= 10.0:
                    last_emit = now
                    heartbeat = json.dumps(
                        {"type": "heartbeat", "status": project_status}
                    )
                    yield f"data: {heartbeat}\n\n"

                if project_status in ("completed", "failed"):
                    break

                await asyncio.sleep(1.5)
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
