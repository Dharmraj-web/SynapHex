from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentResponse(BaseModel):
    """Serialized document metadata matching frontend DocumentsPage."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    processing_status: str
    error_message: str | None = None
    created_at: datetime


class AskDocumentRequest(BaseModel):
    """Question payload for single-document RAG Q&A."""

    question: str = Field(..., min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Question must not be empty.")
        return trimmed


class ChunkReferenceResponse(BaseModel):
    """Chunk provenance reference returned by document Q&A."""

    chunk_id: str | None = None
    chunk_index: int
    snippet: str
    excerpt: str | None = None


class AskDocumentResponse(BaseModel):
    """Grounded document Q&A response with chunk references."""

    answer: str
    references: list[ChunkReferenceResponse]
    source_references: list[ChunkReferenceResponse]
