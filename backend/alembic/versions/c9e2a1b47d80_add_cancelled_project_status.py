"""add_cancelled_project_status

Revision ID: c9e2a1b47d80
Revises: b8d1f2a34c51
Create Date: 2026-12-30 11:50:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "c9e2a1b47d80"
down_revision: Union[str, Sequence[str], None] = "b8d1f2a34c51"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add 'cancelled' state to project_status_enum."""
    op.execute("ALTER TYPE project_status_enum ADD VALUE IF NOT EXISTS 'cancelled'")


def downgrade() -> None:
    """PostgreSQL enum value removal is non-trivial; retain value safely."""
    pass
