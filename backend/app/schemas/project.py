from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreate(BaseModel):
    """Request payload for creating a new research project."""

    title: str | None = Field(default=None, max_length=255)
    query: str = Field(..., min_length=3)
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 3:
            raise ValueError("Research query must be at least 3 characters.")
        return trimmed

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class ProjectResponse(BaseModel):
    """Serialized representation of a user-owned research project."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    query: str
    status: str
    config: dict[str, Any]
    review_iteration_count: int
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
