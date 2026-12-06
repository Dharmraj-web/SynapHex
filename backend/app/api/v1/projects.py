import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.research import ResearchProject
from app.models.user import User
from app.schemas.project import ProjectCreate, ProjectResponse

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
