import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.user import User


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


PROJECT_STATUS_ENUM = Enum(
    "pending",
    "planning",
    "researching",
    "analyzing",
    "reviewing",
    "completed",
    "failed",
    "cancelled",
    name="project_status_enum",
)

TASK_STATUS_ENUM = Enum(
    "pending",
    "in_progress",
    "completed",
    "failed",
    name="task_status_enum",
)

SOURCE_TYPE_ENUM = Enum(
    "web",
    "document",
    name="source_type_enum",
)

VERIFICATION_STATUS_ENUM = Enum(
    "supported",
    "partially_supported",
    "unsupported",
    "contradicted",
    name="verification_status_enum",
)

CONVERSATION_ROLE_ENUM = Enum(
    "user",
    "assistant",
    name="conversation_role_enum",
)


class ResearchProject(Base):
    """Root aggregate for an autonomous research run."""

    __tablename__ = "research_projects"
    __table_args__ = (
        CheckConstraint(
            "review_iteration_count >= 0",
            name="ck_research_projects_review_iteration_non_negative",
        ),
        Index("idx_research_projects_user_created", "user_id", "created_at"),
        Index("idx_research_projects_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        PROJECT_STATUS_ENUM,
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    review_iteration_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped["User"] = relationship("User", back_populates="projects")
    tasks: Mapped[list["ResearchTask"]] = relationship(
        "ResearchTask",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    executions: Mapped[list["AgentExecution"]] = relationship(
        "AgentExecution",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    sources: Mapped[list["ResearchSource"]] = relationship(
        "ResearchSource",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    source_evaluations: Mapped[list["SourceEvaluation"]] = relationship(
        "SourceEvaluation",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    findings: Mapped[list["ResearchFinding"]] = relationship(
        "ResearchFinding",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    verified_claims: Mapped[list["VerifiedClaim"]] = relationship(
        "VerifiedClaim",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reports: Mapped[list["GeneratedReport"]] = relationship(
        "GeneratedReport",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    documents: Mapped[list["Document"]] = relationship(
        "Document",
        back_populates="project",
        passive_deletes=True,
    )
    conversations: Mapped[list["ResearchConversation"]] = relationship(
        "ResearchConversation",
        back_populates="project",
        passive_deletes=True,
    )
    usage_records: Mapped[list["UsageRecord"]] = relationship(
        "UsageRecord",
        back_populates="project",
        passive_deletes=True,
    )


class ResearchTask(Base):
    """Decomposed sub-tasks assigned to specialized worker agents."""

    __tablename__ = "research_tasks"
    __table_args__ = (
        CheckConstraint("priority >= 1", name="ck_research_tasks_priority_min"),
        Index(
            "idx_research_tasks_project_status_priority",
            "project_id",
            "status",
            "priority",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_type: Mapped[str] = mapped_column(String(64), nullable=False)
    task_description: Mapped[str] = mapped_column(Text, nullable=False)
    search_queries: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    status: Mapped[str] = mapped_column(
        TASK_STATUS_ENUM,
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="tasks",
    )
    executions: Mapped[list["AgentExecution"]] = relationship(
        "AgentExecution",
        back_populates="task",
        passive_deletes=True,
    )
    findings: Mapped[list["ResearchFinding"]] = relationship(
        "ResearchFinding",
        back_populates="task",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AgentExecution(Base):
    """Granular audit log of every LangGraph node/agent invocation."""

    __tablename__ = "agent_executions"
    __table_args__ = (
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_agent_executions_duration_non_negative",
        ),
        Index("idx_agent_executions_project_started", "project_id", "started_at"),
        Index("idx_agent_executions_task_id", "task_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    input_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    output_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="executions",
    )
    task: Mapped["ResearchTask | None"] = relationship(
        "ResearchTask",
        back_populates="executions",
    )


class ResearchSource(Base):
    """Deduplicated registry of web pages and internal document references."""

    __tablename__ = "research_sources"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "normalized_url",
            name="uq_research_sources_project_normalized_url",
        ),
        Index("idx_research_sources_project_type", "project_id", "source_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(SOURCE_TYPE_ENUM, nullable=False)
    source_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    author: Mapped[str | None] = mapped_column(Text, nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    relevance_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    credibility_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    credibility_breakdown: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="sources",
    )
    findings: Mapped[list["ResearchFinding"]] = relationship(
        "ResearchFinding",
        back_populates="source",
        passive_deletes=True,
    )


class SourceEvaluation(Base):
    """Audit trail of all discovered sources (accepted and rejected) with scores and rationales."""

    __tablename__ = "source_evaluations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('accepted', 'rejected')",
            name="ck_source_evaluations_status",
        ),
        CheckConstraint(
            "relevance_score >= 0.0 AND relevance_score <= 1.0",
            name="ck_source_evaluations_relevance_range",
        ),
        CheckConstraint(
            "credibility_score IS NULL OR (credibility_score >= 0.0 AND credibility_score <= 1.0)",
            name="ck_source_evaluations_credibility_range",
        ),
        Index("idx_source_evaluations_project_status", "project_id", "status"),
        Index("idx_source_evaluations_project_evaluated", "project_id", "evaluated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_category: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="web",
        server_default=text("'web'"),
    )
    provider: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="web",
        server_default=text("'web'"),
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    author: Mapped[str | None] = mapped_column(Text, nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    relevance_score: Mapped[float] = mapped_column(Float, nullable=False)
    credibility_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    credibility_breakdown: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="source_evaluations",
    )


class ResearchFinding(Base):
    """Atomic categorized evidence notes extracted by worker agents."""

    __tablename__ = "research_findings"
    __table_args__ = (
        Index("idx_research_findings_project_category", "project_id", "category"),
        Index("idx_research_findings_task_id", "task_id"),
        Index("idx_research_findings_source_id", "source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    finding_text: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_level: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="medium",
        server_default=text("'medium'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="findings",
    )
    task: Mapped["ResearchTask"] = relationship(
        "ResearchTask",
        back_populates="findings",
    )
    source: Mapped["ResearchSource | None"] = relationship(
        "ResearchSource",
        back_populates="findings",
    )


class VerifiedClaim(Base):
    """Fact-checking ledger mapping assertions to supporting or contradicting sources."""

    __tablename__ = "verified_claims"
    __table_args__ = (
        CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_verified_claims_confidence_range",
        ),
        Index(
            "idx_verified_claims_project_status",
            "project_id",
            "verification_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        VERIFICATION_STATUS_ENUM,
        nullable=False,
    )
    verification_label: Mapped[str | None] = mapped_column(String(32), nullable=True)
    claim_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metric_value: Mapped[str | None] = mapped_column(String(128), nullable=True)
    timeframe: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    supporting_passage: Mapped[str | None] = mapped_column(Text, nullable=True)
    supporting_source_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    contradicting_source_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    evidence_excerpts: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    claim_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fact_checker_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    contradiction_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="verified_claims",
    )


class GeneratedReport(Base):
    """Versioned final research deliverables with Markdown, JSON sections, and PDFs."""

    __tablename__ = "generated_reports"
    __table_args__ = (
        CheckConstraint(
            "version >= 1",
            name="ck_generated_reports_version_min",
        ),
        UniqueConstraint(
            "project_id",
            "version",
            name="uq_generated_reports_project_version",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    full_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    structured_sections: Mapped[dict[str, Any] | list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    citations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    project: Mapped["ResearchProject"] = relationship(
        "ResearchProject",
        back_populates="reports",
    )


class ResearchConversation(Base):
    """Persistent multi-turn chat history grounded in projects or uploaded documents."""

    __tablename__ = "research_conversations"
    __table_args__ = (
        Index(
            "idx_research_conversations_user_project_created",
            "user_id",
            "project_id",
            "created_at",
        ),
        Index(
            "idx_research_conversations_user_doc_created",
            "user_id",
            "document_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    role: Mapped[str] = mapped_column(CONVERSATION_ROLE_ENUM, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    source_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship("User", back_populates="conversations")
    project: Mapped["ResearchProject | None"] = relationship(
        "ResearchProject",
        back_populates="conversations",
    )
    document: Mapped["Document | None"] = relationship(
        "Document",
        back_populates="conversations",
    )


class UsageRecord(Base):
    """Fine-grained LLM and embedding metering ledger."""

    __tablename__ = "usage_records"
    __table_args__ = (
        CheckConstraint(
            "input_tokens >= 0",
            name="ck_usage_records_input_tokens_non_negative",
        ),
        CheckConstraint(
            "output_tokens >= 0",
            name="ck_usage_records_output_tokens_non_negative",
        ),
        CheckConstraint(
            "latency_ms >= 0",
            name="ck_usage_records_latency_non_negative",
        ),
        Index("idx_usage_records_user_created", "user_id", "created_at"),
        Index("idx_usage_records_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    input_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship("User", back_populates="usage_records")
    project: Mapped["ResearchProject | None"] = relationship(
        "ResearchProject",
        back_populates="usage_records",
    )
