"""add_claim_evidence_fields

Revision ID: d1e4f5a6b7c8
Revises: c9e2a1b47d80
Create Date: 2026-12-30 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d1e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c9e2a1b47d80"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add claim-level evidence fields (contradicting sources, excerpts, category, explanation)."""
    op.add_column(
        "verified_claims",
        sa.Column(
            "contradicting_source_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "verified_claims",
        sa.Column(
            "evidence_excerpts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "verified_claims",
        sa.Column("claim_category", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "verified_claims",
        sa.Column("fact_checker_explanation", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    """Remove claim-level evidence fields."""
    op.drop_column("verified_claims", "fact_checker_explanation")
    op.drop_column("verified_claims", "claim_category")
    op.drop_column("verified_claims", "evidence_excerpts")
    op.drop_column("verified_claims", "contradicting_source_ids")
