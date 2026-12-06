import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Response,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import run_research_pipeline
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.research import (
    AgentExecution,
    GeneratedReport,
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

router = APIRouter()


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

    return [
        AgentExecutionResponse(
            id=str(row.id),
            agent_name=row.agent_name,
            responsibility=str(
                (row.output_summary or {}).get("responsibility")
                or (row.input_summary or {}).get("responsibility")
                or ""
            ),
            status=row.status,
            tasks_completed=int(
                (row.output_summary or {}).get("tasks_completed") or 0
            ),
            error_message=row.error_message,
            duration_ms=row.duration_ms,
            started_at=row.started_at,
            completed_at=row.completed_at,
        )
        for row in rows
    ]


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

    return [
        ResearchSourceResponse(
            id=str(row.id),
            url=row.url,
            title=row.title or row.url,
            domain=row.domain or "",
            published_at=row.published_at,
            snippet=row.snippet or "",
            source_type=row.source_type,
        )
        for row in rows
    ]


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
