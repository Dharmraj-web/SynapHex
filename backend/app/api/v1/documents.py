from pathlib import Path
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
from app.core.database import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas.document import (
    AskDocumentRequest,
    AskDocumentResponse,
    DocumentResponse,
)
from app.services.rag import answer_document_question, ingest_document

router = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
UPLOAD_ROOT = Path(__file__).resolve().parents[3] / "uploads"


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
    """Upload a PDF, DOCX, or TXT file and schedule pgvector ingestion."""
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

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File size exceeds the 10 MB limit.",
        )

    doc_id = uuid.uuid4()
    user_dir = UPLOAD_ROOT / str(current_user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    disk_path = user_dir / f"{doc_id}{ext}"
    disk_path.write_bytes(content)

    doc = Document(
        id=doc_id,
        user_id=current_user.id,
        filename=raw_filename[:255],
        file_type=ext.lstrip("."),
        file_size_bytes=len(content),
        storage_path=str(disk_path),
        processing_status="pending",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    background_tasks.add_task(ingest_document, doc.id, raw_filename, content)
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
    storage_path = Path(doc.storage_path)
    db.delete(doc)
    db.commit()

    if storage_path.exists():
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
