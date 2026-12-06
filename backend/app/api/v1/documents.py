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
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas.document import (
    AskDocumentRequest,
    AskDocumentResponse,
    DocumentResponse,
)
from app.services.rag import (
    answer_document_question,
    ingest_document_from_path,
)

router = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
STREAM_CHUNK_SIZE = 1024 * 1024  # 1 MB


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
) -> Document:
    """Stream an uploaded PDF, DOCX, or TXT file to disk and schedule RAG ingestion."""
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
            if total_bytes > settings.MAX_UPLOAD_SIZE_BYTES:
                tmp_file.close()
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="File exceeds the 5 GB maximum upload limit.",
                )
            tmp_file.write(chunk)
    except HTTPException:
        raise
    except Exception:
        tmp_file.close()
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
        raise
    finally:
        if not tmp_file.closed:
            tmp_file.close()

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

    background_tasks.add_task(
        ingest_document_from_path,
        doc.id,
        raw_filename,
        temp_path,
    )
    return doc


@router.get("", response_model=list[DocumentResponse])
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Document]:
    """List all uploaded documents belonging to the authenticated user."""
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    ).all()
    return list(docs)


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

    if storage_path is not None and storage_path.exists():
        storage_path.unlink(missing_ok=True)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{document_id}/ask", response_model=AskDocumentResponse)
async def ask_document(
    document_id: uuid.UUID,
    payload: AskDocumentRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AskDocumentResponse:
    """Answer a question grounded in an indexed user-owned document."""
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
    return AskDocumentResponse(**result)
