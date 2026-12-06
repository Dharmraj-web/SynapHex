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


class ProjectRunResponse(BaseModel):
    """Response returned when launching a background multi-agent research run."""

    project_id: str
    status: str


class AgentExecutionResponse(BaseModel):
    """Serialized agent execution telemetry matching frontend AgentExecution."""

    id: str
    agent_name: str
    responsibility: str
    status: str
    tasks_completed: int
    error_message: str | None = None
    duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ResearchSourceResponse(BaseModel):
    """Serialized research source matching frontend ResearchSource."""

    id: str
    url: str
    title: str
    domain: str
    published_at: datetime | None = None
    snippet: str
    source_type: str


class ReportCitationResponse(BaseModel):
    """Serialized citation matching frontend ReportCitation."""

    id: str
    title: str
    url: str
    domain: str


class GeneratedReportResponse(BaseModel):
    """Serialized generated report matching frontend GeneratedReport."""

    id: str
    project_id: str
    title: str | None = None
    version: int
    executive_summary: str
    structured_sections: dict[str, Any]
    citations: list[ReportCitationResponse]
    created_at: datetime
