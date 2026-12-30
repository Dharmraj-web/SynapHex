from datetime import datetime, timezone
import asyncio
import json
import time
from typing import Any, Literal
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
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.graph import run_research_pipeline
from app.api.deps import get_current_user
from app.core.database import SessionLocal, get_db, get_engine
from app.core.runtime_state import (
    consume_stream_ticket_async,
    is_run_active,
    issue_stream_ticket_async,
    request_cancellation,
)
from app.core.security import decode_access_token
from app.models.document import Document
from app.models.research import (
    AgentExecution,
    GeneratedReport,
    ResearchConversation,
    ResearchFinding,
    ResearchProject,
    ResearchSource,
    SourceEvaluation,
    VerifiedClaim,
)
from app.models.user import User
from app.schemas.project import (
    AgentExecutionResponse,
    ComparedReportItem,
    GeneratedReportResponse,
    KnowledgeGraphResponse,
    ProjectCreate,
    ProjectResponse,
    ProjectRunResponse,
    ProjectStatsResponse,
    ReportAskRequest,
    ReportAskResponse,
    ReportCitationResponse,
    ReportComparisonResponse,
    ReportConversationMessageResponse,
    ResearchSourceResponse,
    SourceEvaluationResponse,
    SourceEvaluationsSummaryResponse,
    StreamTicketResponse,
    VerifiedClaimResponse,
)
from app.services.export import render_report_docx, render_report_pdf
from app.services.llm import get_llm_provider, record_usage
from app.services.notifications import create_notification
from app.services.research.knowledge_graph import build_knowledge_graph
from app.services.research.relevance import _tokenize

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
    in_sum = row.input_summary or {}
    out_sum = row.output_summary or {}
    return {
        "id": str(row.id),
        "agent_name": row.agent_name,
        "responsibility": str(
            out_sum.get("responsibility")
            or in_sum.get("responsibility")
            or ""
        ),
        "status": row.status,
        "tasks_completed": int(out_sum.get("tasks_completed") or 0),
        "assigned_task": in_sum.get("assigned_task"),
        "sources_retrieved": out_sum.get("sources_retrieved"),
        "findings_produced": out_sum.get("findings_produced"),
        "errors": out_sum.get("errors"),
        "error_message": row.error_message,
        "duration_ms": row.duration_ms,
        "retry_count": int(out_sum.get("retry_count") or 0),
        "tokens_used": int(out_sum.get("tokens_used") or 0),
        "contribution_to_report": out_sum.get("contribution_to_report"),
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
        "canonical_url": row.canonical_url or row.normalized_url,
        "source_category": row.source_category,
        "provider": row.provider,
        "author": row.author,
        "publisher": row.publisher,
        "relevance_score": row.relevance_score,
        "credibility_score": row.credibility_score,
        "decision_reason": row.decision_reason,
        "credibility_breakdown": row.credibility_breakdown,
    }


def _serialize_source_evaluation(row: SourceEvaluation) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "url": row.url,
        "canonical_url": row.canonical_url,
        "title": row.title or row.url,
        "domain": row.domain or "",
        "snippet": row.snippet or "",
        "source_category": row.source_category,
        "provider": row.provider,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "author": row.author,
        "publisher": row.publisher,
        "status": row.status,
        "relevance_score": row.relevance_score,
        "credibility_score": row.credibility_score,
        "decision_reason": row.decision_reason,
        "credibility_breakdown": row.credibility_breakdown,
        "evaluated_at": row.evaluated_at.isoformat() if row.evaluated_at else None,
    }


def _serialize_verified_claim(row: VerifiedClaim) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "claim_id": row.claim_key or str(row.id),
        "claim_text": row.claim_text,
        "claim_category": getattr(row, "claim_category", None),
        "verification_status": row.verification_status,
        "verification_label": row.verification_label or row.verification_status,
        "entity": row.entity,
        "metric_value": row.metric_value,
        "timeframe": row.timeframe,
        "source_url": row.source_url,
        "supporting_passage": row.supporting_passage,
        "supporting_source_ids": list(row.supporting_source_ids or []),
        "contradicting_source_ids": list(getattr(row, "contradicting_source_ids", None) or []),
        "evidence_excerpts": list(getattr(row, "evidence_excerpts", None) or []),
        "fact_checker_explanation": getattr(row, "fact_checker_explanation", None) or row.contradiction_notes,
        "contradiction_notes": row.contradiction_notes,
        "confidence_score": row.confidence_score,
        "created_at": row.created_at.isoformat() if row.created_at else None,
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


async def _resolve_stream_user(
    request: Request,
    project_id: uuid.UUID,
    ticket: str | None,
    token: str | None,
    db: Session,
) -> User:
    unauthorized_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if ticket:
        ticket_user_id = await consume_stream_ticket_async(ticket, str(project_id))
        if not ticket_user_id:
            raise unauthorized_exc
        try:
            user_id = uuid.UUID(ticket_user_id)
        except ValueError as exc:
            raise unauthorized_exc from exc
        user = db.scalar(select(User).where(User.id == user_id))
        if user is None or not user.is_active:
            raise unauthorized_exc
        return user

    raw_token = ""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
    elif token:
        raw_token = token.strip()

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
) -> list[ProjectResponse]:
    """List all research projects owned by the authenticated user."""
    projects = db.scalars(
        select(ResearchProject)
        .where(ResearchProject.user_id == current_user.id)
        .order_by(ResearchProject.created_at.desc())
    ).all()

    claim_counts_rows = db.execute(
        select(VerifiedClaim.project_id, func.count(VerifiedClaim.id))
        .join(ResearchProject, VerifiedClaim.project_id == ResearchProject.id)
        .where(ResearchProject.user_id == current_user.id)
        .group_by(VerifiedClaim.project_id)
    ).all()
    claims_by_project = {pid: int(cnt) for pid, cnt in claim_counts_rows}

    return [
        ProjectResponse(
            id=p.id,
            title=p.title,
            query=p.query,
            status=p.status,
            config=p.config,
            review_iteration_count=p.review_iteration_count,
            verified_claims_count=claims_by_project.get(p.id, 0),
            error_message=p.error_message,
            created_at=p.created_at,
            updated_at=p.updated_at,
            completed_at=p.completed_at,
        )
        for p in projects
    ]


@router.get("/stats", response_model=ProjectStatsResponse)
def get_project_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectStatsResponse:
    """Return aggregate workspace KPI counts for the authenticated user."""
    total_projects = int(
        db.scalar(
            select(func.count(ResearchProject.id)).where(
                ResearchProject.user_id == current_user.id
            )
        )
        or 0
    )
    completed_reports = int(
        db.scalar(
            select(func.count(ResearchProject.id)).where(
                ResearchProject.user_id == current_user.id,
                ResearchProject.status == "completed",
            )
        )
        or 0
    )
    saved_documents = int(
        db.scalar(
            select(func.count(Document.id)).where(
                Document.user_id == current_user.id
            )
        )
        or 0
    )
    verified_claims = int(
        db.scalar(
            select(func.count(VerifiedClaim.id))
            .join(ResearchProject, VerifiedClaim.project_id == ResearchProject.id)
            .where(ResearchProject.user_id == current_user.id)
        )
        or 0
    )
    return ProjectStatsResponse(
        total_projects=total_projects,
        completed_reports=completed_reports,
        saved_documents=saved_documents,
        verified_claims=verified_claims,
    )


@router.get("/compare", response_model=ReportComparisonResponse)
def compare_project_reports(
    ids: str = Query(..., description="Comma-separated project UUIDs to compare"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportComparisonResponse:
    """Compare two or more user-owned completed research reports side-by-side."""
    raw_ids = [item.strip() for item in ids.split(",") if item.strip()]
    if len(raw_ids) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least two project IDs to compare.",
        )

    compared: list[ComparedReportItem] = []
    topic_sets: list[set[str]] = []

    for raw_id in raw_ids[:5]:
        try:
            pid = uuid.UUID(raw_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid project UUID '{raw_id}'.",
            ) from exc

        project = _get_user_project_or_404(db, pid, current_user.id)
        report = db.scalar(
            select(GeneratedReport)
            .where(GeneratedReport.project_id == project.id)
            .order_by(GeneratedReport.version.desc())
        )
        if report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Generated report not found for project '{project.id}'.",
            )
        claims_count = len(
            db.scalars(
                select(VerifiedClaim.id).where(VerifiedClaim.project_id == project.id)
            ).all()
        )
        sections = (
            dict(report.structured_sections)
            if isinstance(report.structured_sections, dict)
            else {}
        )
        q_eval = sections.get("_quality_evaluation") or {}
        tokens = set(
            _tokenize(
                f"{project.title} {report.executive_summary} {sections.get('findings', '')}"
            )
        )
        top_tokens = sorted(tokens)[:12]
        topic_sets.append(tokens)

        compared.append(
            ComparedReportItem(
                project_id=str(project.id),
                title=project.title,
                query=project.query,
                version=report.version,
                executive_summary=report.executive_summary,
                quality_score=q_eval.get("overall_score"),
                quality_gate=q_eval.get("quality_gate"),
                citations_count=len(report.citations or []),
                claims_count=claims_count,
                key_topics=top_tokens,
            )
        )

    overlap = sorted(set.intersection(*topic_sets))[:15] if topic_sets else []
    divergences: list[str] = []
    scores = [c.quality_score for c in compared if c.quality_score is not None]
    if len(scores) >= 2 and max(scores) - min(scores) >= 5.0:
        divergences.append(
            f"Quality score spread of {max(scores) - min(scores):.1f} points across compared reports."
        )
    cit_counts = [c.citations_count for c in compared]
    if cit_counts and max(cit_counts) != min(cit_counts):
        divergences.append(
            f"Citation depth differs ({min(cit_counts)} vs {max(cit_counts)} cited sources)."
        )

    return ReportComparisonResponse(
        reports=compared,
        overlapping_topics=overlap,
        divergences=divergences,
    )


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
    pid_str = str(project.id)
    if is_run_active(pid_str) or project.status in {
        "planning",
        "researching",
        "analyzing",
        "reviewing",
    }:
        return ProjectRunResponse(project_id=pid_str, status="already_running")

    project.error_message = None
    project.completed_at = None
    project.status = "pending"
    db.commit()

    background_tasks.add_task(
        run_research_pipeline,
        pid_str,
        str(current_user.id),
        project.query,
        project.config,
    )
    return ProjectRunResponse(project_id=pid_str, status="started")


@router.post(
    "/{project_id}/cancel",
    response_model=ProjectRunResponse,
    status_code=status.HTTP_200_OK,
)
def cancel_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectRunResponse:
    """Cancel an active research run and mark the project stopped."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    pid_str = str(project.id)
    request_cancellation(pid_str)
    if project.status in {"pending", "planning", "researching", "analyzing", "reviewing"}:
        project.status = "cancelled"
        project.error_message = "Cancelled by user."
        project.completed_at = datetime.now(timezone.utc)
        db.commit()
        project_label = (
            getattr(project, "title", None)
            or getattr(project, "query", None)
            or "research project"
        )
        create_notification(
            user_id=current_user.id,
            type="research_cancelled",
            title="Investigation cancelled",
            message=f'Stopped run for "{project_label}".',
            link_url=f"/workspace?projectId={pid_str}",
            db=db,
        )
    return ProjectRunResponse(project_id=pid_str, status="cancelled")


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
    "/{project_id}/sources/evaluations",
    response_model=SourceEvaluationsSummaryResponse,
)
def list_project_source_evaluations(
    project_id: uuid.UUID,
    status_filter: Literal["accepted", "rejected"] | None = Query(
        default=None, alias="status"
    ),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SourceEvaluationsSummaryResponse:
    """List accepted and rejected source evaluation records for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    all_rows = db.scalars(
        select(SourceEvaluation)
        .where(SourceEvaluation.project_id == project.id)
        .order_by(SourceEvaluation.evaluated_at.asc())
    ).all()

    accepted_count = sum(1 for row in all_rows if row.status == "accepted")
    rejected_count = sum(1 for row in all_rows if row.status == "rejected")
    filtered = (
        [row for row in all_rows if row.status == status_filter]
        if status_filter is not None
        else all_rows
    )

    return SourceEvaluationsSummaryResponse(
        project_id=str(project.id),
        discovered_count=len(all_rows),
        accepted_count=accepted_count,
        rejected_count=rejected_count,
        evaluations=[
            SourceEvaluationResponse(**_serialize_source_evaluation(row))
            for row in filtered
        ],
    )


@router.get(
    "/{project_id}/claims",
    response_model=list[VerifiedClaimResponse],
)
def list_project_claims(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerifiedClaimResponse]:
    """List verified claims and evidence provenance for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    rows = db.scalars(
        select(VerifiedClaim)
        .where(VerifiedClaim.project_id == project.id)
        .order_by(VerifiedClaim.created_at.asc())
    ).all()
    return [VerifiedClaimResponse(**_serialize_verified_claim(row)) for row in rows]


@router.get(
    "/{project_id}/knowledge-graph",
    response_model=KnowledgeGraphResponse,
)
def get_project_knowledge_graph(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeGraphResponse:
    """Extract an entity-claim-source knowledge graph for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    sources = [
        _serialize_source(r)
        for r in db.scalars(
            select(ResearchSource).where(ResearchSource.project_id == project.id)
        ).all()
    ]
    claims = [
        _serialize_verified_claim(r)
        for r in db.scalars(
            select(VerifiedClaim).where(VerifiedClaim.project_id == project.id)
        ).all()
    ]
    findings = [
        _serialize_finding(r)
        for r in db.scalars(
            select(ResearchFinding).where(ResearchFinding.project_id == project.id)
        ).all()
    ]
    graph_data = build_knowledge_graph(
        query=project.query,
        sources=sources,
        claims=claims,
        findings=findings,
    )
    return KnowledgeGraphResponse(
        project_id=str(project.id),
        nodes=graph_data["nodes"],
        edges=graph_data["edges"],
    )


@router.post(
    "/{project_id}/report/ask",
    response_model=ReportAskResponse,
)
async def ask_project_report(
    project_id: uuid.UUID,
    payload: ReportAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportAskResponse:
    """Answer a follow-up question strictly grounded in the generated report and verified claims."""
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

    claim_rows = db.scalars(
        select(VerifiedClaim).where(VerifiedClaim.project_id == project.id)
    ).all()
    claims_context = "\n".join(
        f"- [{c.verification_label or c.verification_status}] {c.claim_text} (source: {c.source_url or 'n/a'})"
        for c in claim_rows[:25]
    )
    sections = (
        dict(report.structured_sections)
        if isinstance(report.structured_sections, dict)
        else {}
    )
    report_context = "\n\n".join(
        [
            f"Executive Summary:\n{report.executive_summary}",
            *(
                f"{k}:\n{v}"
                for k, v in sections.items()
                if not k.startswith("_") and isinstance(v, str) and v.strip()
            ),
        ]
    )

    system_instruction = (
        "You are Synaphex's grounded Report Q&A Assistant. "
        "Answer the user's question strictly using the provided report sections and verified claims. "
        "If the report does not contain the answer, state that clearly without inventing facts."
    )
    prompt = (
        f"Report Title: {project.title}\n\n"
        f"Report Content:\n{report_context[:12000]}\n\n"
        f"Verified Claims:\n{claims_context or 'None'}\n\n"
        f"User Question: {payload.question}"
    )

    provider = get_llm_provider()
    llm_resp = await provider.generate_text(
        prompt=prompt,
        system_instruction=system_instruction,
        temperature=0.1,
    )
    record_usage(
        db=db,
        user_id=current_user.id,
        llm_response=llm_resp,
        operation_type="report_qa",
        project_id=project.id,
    )

    citations = [
        ReportCitationResponse(
            id=str(item.get("id") or f"src-{idx + 1}"),
            title=str(item.get("title") or item.get("url") or f"Source {idx + 1}"),
            url=str(item.get("url") or ""),
            domain=str(item.get("domain") or ""),
            source_category=item.get("source_category"),
            credibility_score=item.get("credibility_score"),
            credibility_score_100=item.get("credibility_score_100"),
            credibility_tier=item.get("credibility_tier"),
            published_date=str(item.get("published_date")) if item.get("published_date") else None,
            author=item.get("author"),
            organization=item.get("organization"),
            provider=item.get("provider"),
            supporting_passage=item.get("supporting_passage"),
        )
        for idx, item in enumerate(report.citations or [])
        if isinstance(item, dict)
    ]

    db.add(
        ResearchConversation(
            user_id=current_user.id,
            project_id=project.id,
            role="user",
            message=payload.question,
            source_references=[],
        )
    )
    db.add(
        ResearchConversation(
            user_id=current_user.id,
            project_id=project.id,
            role="assistant",
            message=llm_resp.text.strip(),
            source_references=[c.model_dump() for c in citations[:5]],
        )
    )
    db.commit()

    return ReportAskResponse(
        project_id=str(project.id),
        question=payload.question,
        answer=llm_resp.text.strip(),
        citations=citations[:5],
    )


@router.get(
    "/{project_id}/report/conversations",
    response_model=list[ReportConversationMessageResponse],
)
def list_report_conversations(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReportConversationMessageResponse]:
    """Return persisted Report Q&A messages for a user-owned project."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    rows = db.scalars(
        select(ResearchConversation)
        .where(
            ResearchConversation.user_id == current_user.id,
            ResearchConversation.project_id == project.id,
        )
        .order_by(ResearchConversation.created_at.asc())
    ).all()
    return [
        ReportConversationMessageResponse(
            id=str(row.id),
            role=row.role,
            message=row.message,
            created_at=row.created_at,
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
        dict(report.structured_sections)
        if isinstance(report.structured_sections, dict)
        else {}
    )
    quality_eval = sections.pop("_quality_evaluation", None)
    citations = [
        ReportCitationResponse(
            id=str(item.get("id") or f"src-{idx + 1}"),
            title=str(item.get("title") or item.get("url") or f"Source {idx + 1}"),
            url=str(item.get("url") or ""),
            domain=str(item.get("domain") or ""),
            source_category=item.get("source_category"),
            credibility_score=item.get("credibility_score"),
            credibility_score_100=item.get("credibility_score_100"),
            credibility_tier=item.get("credibility_tier"),
            published_date=str(item.get("published_date")) if item.get("published_date") else None,
            author=item.get("author"),
            organization=item.get("organization"),
            provider=item.get("provider"),
            supporting_passage=item.get("supporting_passage"),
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
        quality_evaluation=quality_eval,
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


@router.get("/{project_id}/report/docx")
def export_project_report_docx(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Render and download the latest generated report as a DOCX document."""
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

    docx_bytes = render_report_docx(project.title, report)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="synaphex-report-{project_id}.docx"'
        },
    )


@router.post(
    "/{project_id}/stream-ticket",
    response_model=StreamTicketResponse,
)
async def create_stream_ticket(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamTicketResponse:
    """Issue a short-lived single-use opaque ticket for SSE streaming without exposing JWT in URLs."""
    project = _get_user_project_or_404(db, project_id, current_user.id)
    ticket = await issue_stream_ticket_async(str(current_user.id), str(project.id), ttl_seconds=60.0)
    return StreamTicketResponse(ticket=ticket, expires_in_seconds=60)


@router.get("/{project_id}/stream")
async def stream_project_events(
    project_id: uuid.UUID,
    request: Request,
    ticket: str | None = Query(default=None),
    token: str | None = Query(default=None),
    last_event_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream real-time project, agent, source, and finding updates over SSE with resume support."""
    user = await _resolve_stream_user(request, project_id, ticket, token, db)
    _get_user_project_or_404(db, project_id, user.id)

    header_last_id = request.headers.get("last-event-id")
    resume_seq = last_event_id or (int(header_last_id) if header_last_id and header_last_id.isdigit() else 0)

    async def event_generator():
        last_signature: str | None = None
        last_emit = 0.0
        last_source_counts: tuple[int, int, int] = (0, 0, 0)
        event_seq = resume_seq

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
                    eval_rows = session.scalars(
                        select(SourceEvaluation)
                        .where(SourceEvaluation.project_id == project.id)
                        .order_by(SourceEvaluation.evaluated_at.asc())
                    ).all()
                    finding_rows = session.scalars(
                        select(ResearchFinding)
                        .where(ResearchFinding.project_id == project.id)
                        .order_by(ResearchFinding.created_at.asc())
                    ).all()
                    claim_rows = session.scalars(
                        select(VerifiedClaim)
                        .where(VerifiedClaim.project_id == project.id)
                        .order_by(VerifiedClaim.created_at.asc())
                    ).all()
                    latest_report = session.scalar(
                        select(GeneratedReport)
                        .where(GeneratedReport.project_id == project.id)
                        .order_by(GeneratedReport.version.desc())
                    )

                    executions = [_serialize_execution(r) for r in exec_rows]
                    sources = [_serialize_source(r) for r in src_rows]
                    findings = [_serialize_finding(r) for r in finding_rows]
                    claims = [_serialize_verified_claim(r) for r in claim_rows]
                    sources_discovered = len(eval_rows) if eval_rows else len(sources)
                    sources_accepted = (
                        sum(1 for r in eval_rows if r.status == "accepted")
                        if eval_rows
                        else len(sources)
                    )
                    sources_rejected = (
                        sum(1 for r in eval_rows if r.status == "rejected")
                        if eval_rows
                        else 0
                    )
                    claims_extracted = len(claims)
                    claims_verified = sum(
                        1
                        for c in claims
                        if c.get("verification_label") in {"verified", "partially_verified"}
                        or c.get("verification_status") in {"supported", "partially_supported"}
                    )
                    claims_rejected = sum(
                        1
                        for c in claims
                        if c.get("verification_label") in {"unsupported", "conflicting", "outdated"}
                        or c.get("verification_status") in {"unsupported", "contradicted"}
                    )
                    q_eval = (
                        (latest_report.structured_sections or {}).get("_quality_evaluation")
                        if latest_report and isinstance(latest_report.structured_sections, dict)
                        else None
                    )
                    quality_gate_status = q_eval.get("quality_gate") if isinstance(q_eval, dict) else None
                    quality_score = q_eval.get("overall_score") if isinstance(q_eval, dict) else None
                    active_exec = next(
                        (e for e in reversed(executions) if e.get("status") in {"running", "started", "in_progress"}),
                        executions[-1] if executions else None,
                    )
                    active_agent = active_exec.get("agent_name") if active_exec else None
                    active_task = (active_exec.get("assigned_task") or active_exec.get("responsibility")) if active_exec else None
                    completed_roles = {
                        str(e.get("agent_name") or "").lower()
                        for e in executions
                        if e.get("status") in {"completed", "degraded"}
                    }
                    # Real execution progress computed strictly from completed pipeline roles (8 core pipeline stages)
                    progress_percent = (
                        100
                        if project.status == "completed"
                        else min(95, round((len(completed_roles) / 8.0) * 100))
                    )
                    project_status = project.status
                    error_message = project.error_message
                finally:
                    session.close()

                current_counts = (
                    sources_discovered,
                    sources_accepted,
                    sources_rejected,
                )
                if current_counts != last_source_counts:
                    prev_disc, prev_acc, prev_rej = last_source_counts
                    last_source_counts = current_counts
                    if sources_discovered > prev_disc:
                        yield (
                            "data: "
                            + json.dumps(
                                {
                                    "type": "sources_discovered",
                                    "status": project_status,
                                    "agent_name": "Specialized Researchers",
                                    "count": sources_discovered,
                                    "message": f"Discovered {sources_discovered} candidate sources.",
                                }
                            )
                            + "\n\n"
                        )
                    if sources_accepted > prev_acc:
                        yield (
                            "data: "
                            + json.dumps(
                                {
                                    "type": "sources_accepted",
                                    "status": project_status,
                                    "agent_name": "Specialized Researchers",
                                    "count": sources_accepted,
                                    "message": f"Accepted and scored {sources_accepted} credible sources.",
                                }
                            )
                            + "\n\n"
                        )
                    if sources_rejected > prev_rej:
                        yield (
                            "data: "
                            + json.dumps(
                                {
                                    "type": "sources_rejected",
                                    "status": project_status,
                                    "agent_name": "Specialized Researchers",
                                    "count": sources_rejected,
                                    "message": f"Rejected {sources_rejected} low-relevance or duplicate sources.",
                                }
                            )
                            + "\n\n"
                        )

                payload: dict[str, Any] = {
                    "type": "snapshot",
                    "status": project_status,
                    "error_message": error_message,
                    "executions": executions,
                    "sources": sources,
                    "findings": findings,
                    "sources_discovered": sources_discovered,
                    "sources_accepted": sources_accepted,
                    "sources_rejected": sources_rejected,
                    "claims_extracted": claims_extracted,
                    "claims_verified": claims_verified,
                    "claims_rejected": claims_rejected,
                    "active_agent": active_agent,
                    "active_task": active_task,
                    "quality_gate": quality_gate_status,
                    "quality_score": quality_score,
                    "progress_percent": progress_percent,
                    "claims": claims,
                    "iterations": project.review_iteration_count,
                }
                signature = json.dumps(payload, sort_keys=True)
                now = time.monotonic()

                if signature != last_signature:
                    last_signature = signature
                    last_emit = now
                    event_seq += 1
                    yield f"id: {event_seq}\ndata: {signature}\n\n"
                elif now - last_emit >= 10.0:
                    last_emit = now
                    event_seq += 1
                    heartbeat = json.dumps(
                        {"type": "heartbeat", "status": project_status}
                    )
                    yield f"id: {event_seq}\ndata: {heartbeat}\n\n"

                if project_status in ("completed", "failed", "cancelled"):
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
