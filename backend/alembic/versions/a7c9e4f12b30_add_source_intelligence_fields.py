"""add_source_intelligence_fields

Revision ID: a7c9e4f12b30
Revises: 5b6eb3296c50
Create Date: 2026-12-16 13:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a7c9e4f12b30"
down_revision: Union[str, Sequence[str], None] = "5b6eb3296c50"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add Phase 1 Research Intelligence Engine columns and source_evaluations table."""
    op.add_column("research_sources", sa.Column("canonical_url", sa.Text(), nullable=True))
    op.add_column("research_sources", sa.Column("source_category", sa.String(length=32), nullable=True))
    op.add_column("research_sources", sa.Column("provider", sa.String(length=64), nullable=True))
    op.add_column("research_sources", sa.Column("author", sa.Text(), nullable=True))
    op.add_column("research_sources", sa.Column("publisher", sa.String(length=255), nullable=True))
    op.add_column("research_sources", sa.Column("relevance_score", sa.Float(), nullable=True))
    op.add_column("research_sources", sa.Column("credibility_score", sa.Float(), nullable=True))
    op.add_column("research_sources", sa.Column("decision_reason", sa.Text(), nullable=True))
    op.add_column(
        "research_sources",
        sa.Column(
            "credibility_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )

    op.create_table(
        "source_evaluations",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column(
            "source_category",
            sa.String(length=32),
            server_default=sa.text("'web'"),
            nullable=False,
        ),
        sa.Column(
            "provider",
            sa.String(length=64),
            server_default=sa.text("'web'"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("publisher", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("relevance_score", sa.Float(), nullable=False),
        sa.Column("credibility_score", sa.Float(), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=False),
        sa.Column(
            "credibility_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('accepted', 'rejected')",
            name="ck_source_evaluations_status",
        ),
        sa.CheckConstraint(
            "relevance_score >= 0.0 AND relevance_score <= 1.0",
            name="ck_source_evaluations_relevance_range",
        ),
        sa.CheckConstraint(
            "credibility_score IS NULL OR (credibility_score >= 0.0 AND credibility_score <= 1.0)",
            name="ck_source_evaluations_credibility_range",
        ),
        sa.ForeignKeyConstraint(["project_id"], ["research_projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_source_evaluations_project_status",
        "source_evaluations",
        ["project_id", "status"],
        unique=False,
    )
    op.create_index(
        "idx_source_evaluations_project_evaluated",
        "source_evaluations",
        ["project_id", "evaluated_at"],
        unique=False,
    )


def downgrade() -> None:
    """Revert Phase 1 Research Intelligence Engine schema additions."""
    op.drop_index("idx_source_evaluations_project_evaluated", table_name="source_evaluations")
    op.drop_index("idx_source_evaluations_project_status", table_name="source_evaluations")
    op.drop_table("source_evaluations")

    op.drop_column("research_sources", "credibility_breakdown")
    op.drop_column("research_sources", "decision_reason")
    op.drop_column("research_sources", "credibility_score")
    op.drop_column("research_sources", "relevance_score")
    op.drop_column("research_sources", "publisher")
    op.drop_column("research_sources", "author")
    op.drop_column("research_sources", "provider")
    op.drop_column("research_sources", "source_category")
    op.drop_column("research_sources", "canonical_url")
