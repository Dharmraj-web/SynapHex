"""add_phase3_evidence_fields

Revision ID: b8d1f2a34c51
Revises: a7c9e4f12b30
Create Date: 2026-12-16 13:16:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b8d1f2a34c51"
down_revision: Union[str, Sequence[str], None] = "a7c9e4f12b30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add Phase 3 evidence extraction and verification metadata columns to verified_claims."""
    op.add_column("verified_claims", sa.Column("verification_label", sa.String(length=32), nullable=True))
    op.add_column("verified_claims", sa.Column("claim_key", sa.String(length=64), nullable=True))
    op.add_column("verified_claims", sa.Column("entity", sa.String(length=255), nullable=True))
    op.add_column("verified_claims", sa.Column("metric_value", sa.String(length=128), nullable=True))
    op.add_column("verified_claims", sa.Column("timeframe", sa.String(length=64), nullable=True))
    op.add_column("verified_claims", sa.Column("source_url", sa.Text(), nullable=True))
    op.add_column("verified_claims", sa.Column("supporting_passage", sa.Text(), nullable=True))


def downgrade() -> None:
    """Revert Phase 3 evidence metadata columns."""
    op.drop_column("verified_claims", "supporting_passage")
    op.drop_column("verified_claims", "source_url")
    op.drop_column("verified_claims", "timeframe")
    op.drop_column("verified_claims", "metric_value")
    op.drop_column("verified_claims", "entity")
    op.drop_column("verified_claims", "claim_key")
    op.drop_column("verified_claims", "verification_label")
