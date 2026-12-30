import asyncio
import os
from pathlib import Path
import tempfile
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.runtime_state import (
    clear_document_ingestion_progress,
    get_document_ingestion_progress,
    set_document_ingestion_progress,
)
from app.models.document import Document, DocumentChunk
from app.models.research import ResearchConversation
from app.models.user import User
from app.schemas.document import (
    AskDocumentRequest,
    AskDocumentResponse,
    DocumentConversationMessageResponse,
    DocumentResponse,
)
from app.services.rag import (
    answer_document_question,
    ingest_document_from_path,
)

router = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
STREAM_CHUNK_SIZE = 2 * 1024 * 1024  # 2 MB async streaming chunks


def _get_user_document_or_404(
    db: Session,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Document:
    doc = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return doc


def _to_document_response(doc: Document, chunk_count: int = 0) -> DocumentResponse:
    progress = get_document_ingestion_progress(str(doc.id))
    stage = (
        progress.get("stage")
        if progress and doc.processing_status in {"pending", "processing"}
        else doc.processing_status
    )
    processed_chunks = (
        int(progress.get("processed_chunks") or 0)
        if progress and doc.processing_status in {"pending", "processing"}
        else chunk_count
    )
    total_chunks = (
        int(progress.get("total_chunks") or 0)
        if progress and doc.processing_status in {"pending", "processing"}
        else chunk_count
    )
    return DocumentResponse(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        processing_status=doc.processing_status,
        ingestion_stage=stage,
        processed_chunks=processed_chunks,
        total_chunks=total_chunks,
        chunk_count=chunk_count,
        error_message=doc.error_message,
        created_at=doc.created_at,
    )


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Stream an uploaded PDF, DOCX, or TXT file to disk (2 MB chunks, max 1 GB) and schedule RAG ingestion."""
    raw_filename = Path(file.filename or "").name.strip()
    if not raw_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is required.",
        )

    ext = Path(raw_filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed types: .pdf, .docx, .txt.",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_BYTES
    limit_label = (
        f"{max_bytes // (1024 * 1024 * 1024)} GB"
        if max_bytes >= 1024 * 1024 * 1024
        else f"{max(1, max_bytes // (1024 * 1024))} MB"
    )
    temp_path = ""
    total_bytes = 0
    tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    temp_path = tmp_file.name

    try:
        while True:
            chunk = await file.read(STREAM_CHUNK_SIZE)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                await asyncio.to_thread(tmp_file.close)
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"File exceeds the {limit_label} maximum upload limit.",
                )
            await asyncio.to_thread(tmp_file.write, chunk)
    except HTTPException:
        raise
    except Exception:
        if not tmp_file.closed:
            await asyncio.to_thread(tmp_file.close)
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
        raise
    finally:
        if not tmp_file.closed:
            await asyncio.to_thread(tmp_file.close)

    if total_bytes == 0:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        user_id=current_user.id,
        filename=raw_filename[:255],
        file_type=ext.lstrip("."),
        file_size_bytes=total_bytes,
        storage_path=temp_path,
        processing_status="pending",
    )

    try:
        db.add(doc)
        db.commit()
        db.refresh(doc)
    except Exception:
        db.rollback()
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise

    set_document_ingestion_progress(
        str(doc.id), stage="extracting", processed_chunks=0, total_chunks=0
    )
    background_tasks.add_task(
        ingest_document_from_path,
        doc.id,
        raw_filename,
        temp_path,
    )
    return _to_document_response(doc, chunk_count=0)


@router.get("", response_model=list[DocumentResponse])
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    """List all uploaded documents belonging to the authenticated user."""
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    ).all()

    counts_rows = db.execute(
        select(DocumentChunk.document_id, func.count(DocumentChunk.id))
        .where(DocumentChunk.user_id == current_user.id)
        .group_by(DocumentChunk.document_id)
    ).all()
    counts_by_doc = {doc_id: int(count) for doc_id, count in counts_rows}

    return [_to_document_response(doc, counts_by_doc.get(doc.id, 0)) for doc in docs]


@router.post("/{document_id}/retry", response_model=DocumentResponse)
def retry_document_ingestion(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Retry ingestion for a failed document if its staged file is still on disk."""
    doc = _get_user_document_or_404(db, document_id, current_user.id)
    if doc.processing_status not in {"failed", "pending"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document '{doc.filename}' has status '{doc.processing_status}' and does not need retry.",
        )
    if not doc.storage_path or not os.path.exists(doc.storage_path):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Original uploaded file is no longer available on disk. Please re-upload the file.",
        )

    doc.processing_status = "pending"
    doc.error_message = None
    db.commit()
    db.refresh(doc)

    set_document_ingestion_progress(
        str(doc.id), stage="extracting", processed_chunks=0, total_chunks=0
    )
    background_tasks.add_task(
        ingest_document_from_path,
        doc.id,
        doc.filename,
        doc.storage_path,
    )
    return _to_document_response(doc, chunk_count=0)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a user-owned document and remove its stored file if present."""
    doc = _get_user_document_or_404(db, document_id, current_user.id)
    storage_path = Path(doc.storage_path) if doc.storage_path else None
    db.delete(doc)
    db.commit()
    clear_document_ingestion_progress(str(document_id))

    if storage_path is not None and storage_path.exists():
        storage_path.unlink(missing_ok=True)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{document_id}/conversations",
    response_model=list[DocumentConversationMessageResponse],
)
def list_document_conversations(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentConversationMessageResponse]:
    """Return persisted Q&A conversation history for a user-owned document."""
    doc = _get_user_document_or_404(db, document_id, current_user.id)
    rows = db.scalars(
        select(ResearchConversation)
        .where(
            ResearchConversation.user_id == current_user.id,
            ResearchConversation.document_id == doc.id,
        )
        .order_by(ResearchConversation.created_at.asc())
    ).all()
    return [
        DocumentConversationMessageResponse(
            id=str(row.id),
            role=row.role,
            message=row.message,
            source_references=list(row.source_references or []),
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/{document_id}/ask", response_model=AskDocumentResponse)
async def ask_document(
    document_id: uuid.UUID,
    payload: AskDocumentRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AskDocumentResponse:
    """Answer a question grounded exclusively in an indexed user-owned document and persist the turn."""
    doc = _get_user_document_or_404(db, document_id, current_user.id)
    if doc.processing_status != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document '{doc.filename}' is currently '{doc.processing_status}'. Wait until status is 'ready'.",
        )

    result = await answer_document_question(
        db=db,
        user_id=current_user.id,
        document_id=doc.id,
        question=payload.question,
    )

    db.add(
        ResearchConversation(
            user_id=current_user.id,
            document_id=doc.id,
            role="user",
            message=payload.question,
            source_references=[],
        )
    )
    db.add(
        ResearchConversation(
            user_id=current_user.id,
            document_id=doc.id,
            role="assistant",
            message=result["answer"],
            source_references=result["references"],
        )
    )
    db.commit()

    return AskDocumentResponse(**result)
