from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentResponse(BaseModel):
    """Serialized document metadata with live ingestion stage and chunk progress."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    processing_status: str
    ingestion_stage: str | None = None
    processed_chunks: int = 0
    total_chunks: int = 0
    chunk_count: int = 0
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
    page: int | None = None
    section: str | None = None
    snippet: str
    excerpt: str | None = None


class AskDocumentResponse(BaseModel):
    """Grounded document Q&A response with chunk references."""

    answer: str
    references: list[ChunkReferenceResponse]
    source_references: list[ChunkReferenceResponse]


class DocumentConversationMessageResponse(BaseModel):
    """Persisted Q&A message tied to a user-owned document."""

    id: str
    role: str
    message: str
    source_references: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
