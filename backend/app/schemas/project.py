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
    verified_claims_count: int = 0
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class ProjectStatsResponse(BaseModel):
    """Aggregate workspace metrics for Dashboard KPI cards."""

    total_projects: int = 0
    completed_reports: int = 0
    saved_documents: int = 0
    verified_claims: int = 0


class StreamTicketResponse(BaseModel):
    """Short-lived single-use SSE connection ticket."""

    ticket: str
    expires_in_seconds: int = 60


class ReportConversationMessageResponse(BaseModel):
    """Persisted Q&A message tied to a project's report."""

    id: str
    role: str
    message: str
    created_at: datetime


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
    assigned_task: str | None = None
    sources_retrieved: int | None = None
    findings_produced: int | None = None
    errors: list[str] | None = None
    error_message: str | None = None
    duration_ms: int | None = None
    retry_count: int = 0
    tokens_used: int = 0
    contribution_to_report: str | None = None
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
    canonical_url: str | None = None
    source_category: str | None = None
    provider: str | None = None
    author: str | None = None
    publisher: str | None = None
    relevance_score: float | None = None
    credibility_score: float | None = None
    decision_reason: str | None = None
    credibility_breakdown: dict[str, Any] | None = None


class SourceEvaluationResponse(BaseModel):
    """Serialized evaluation audit record for an accepted or rejected candidate source."""

    id: str
    url: str
    canonical_url: str
    title: str
    domain: str
    snippet: str
    source_category: str
    provider: str
    published_at: datetime | None = None
    author: str | None = None
    publisher: str | None = None
    status: str
    relevance_score: float
    credibility_score: float | None = None
    decision_reason: str
    credibility_breakdown: dict[str, Any] | None = None
    evaluated_at: datetime | None = None


class SourceEvaluationsSummaryResponse(BaseModel):
    """Project-level source discovery, filtering, and credibility audit summary."""

    project_id: str
    discovered_count: int
    accepted_count: int
    rejected_count: int
    evaluations: list[SourceEvaluationResponse]


class VerifiedClaimResponse(BaseModel):
    """Serialized evidence claim with verification status and source links."""

    id: str
    claim_id: str | None = None
    claim_text: str
    claim_category: str | None = None
    verification_status: str
    verification_label: str | None = None
    entity: str | None = None
    metric_value: str | None = None
    timeframe: str | None = None
    source_url: str | None = None
    supporting_passage: str | None = None
    supporting_source_ids: list[str] = Field(default_factory=list)
    contradicting_source_ids: list[str] = Field(default_factory=list)
    evidence_excerpts: list[str] = Field(default_factory=list)
    fact_checker_explanation: str | None = None
    contradiction_notes: str | None = None
    confidence_score: float
    created_at: datetime | None = None


class KnowledgeGraphNode(BaseModel):
    id: str
    label: str
    type: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeGraphEdge(BaseModel):
    id: str
    source: str
    target: str
    relation: str


class KnowledgeGraphResponse(BaseModel):
    project_id: str
    nodes: list[KnowledgeGraphNode]
    edges: list[KnowledgeGraphEdge]


class ComparedReportItem(BaseModel):
    project_id: str
    title: str
    query: str
    version: int
    executive_summary: str
    quality_score: float | None = None
    quality_gate: str | None = None
    citations_count: int
    claims_count: int
    key_topics: list[str] = Field(default_factory=list)


class ReportComparisonResponse(BaseModel):
    reports: list[ComparedReportItem]
    overlapping_topics: list[str] = Field(default_factory=list)
    divergences: list[str] = Field(default_factory=list)


class ReportCitationResponse(BaseModel):
    """Serialized citation matching frontend ReportCitation."""

    id: str
    title: str
    url: str
    domain: str
    source_category: str | None = None
    credibility_score: float | None = None
    credibility_score_100: int | None = None
    credibility_tier: str | None = None
    published_date: str | None = None
    author: str | None = None
    organization: str | None = None
    provider: str | None = None
    supporting_passage: str | None = None


class GeneratedReportResponse(BaseModel):
    """Serialized generated report matching frontend GeneratedReport."""

    id: str
    project_id: str
    title: str | None = None
    version: int
    executive_summary: str
    structured_sections: dict[str, Any]
    citations: list[ReportCitationResponse]
    quality_evaluation: dict[str, Any] | None = None
    created_at: datetime


class ReportAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)


class ReportAskResponse(BaseModel):
    project_id: str
    question: str
    answer: str
    citations: list[ReportCitationResponse] = Field(default_factory=list)
