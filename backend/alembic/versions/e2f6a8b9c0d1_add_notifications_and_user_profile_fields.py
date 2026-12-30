"""add_notifications_and_user_profile_fields

Revision ID: e2f6a8b9c0d1
Revises: d1e4f5a6b7c8
Create Date: 2026-12-30 13:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e2f6a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "d1e4f5a6b7c8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add profile fields to users, create user_avatars, and create notifications table."""
    op.add_column("users", sa.Column("full_name", sa.String(length=150), nullable=True))
    op.add_column("users", sa.Column("bio", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("role_title", sa.String(length=80), nullable=True))
    op.add_column("users", sa.Column("organization", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("location", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("website_url", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("avatar_updated_at", sa.DateTime(timezone=True), nullable=True))

    # Backfill full_name, organization, and role_title from existing user_profiles records
    op.execute(
        """
        UPDATE users u
        SET
            full_name = COALESCE(u.full_name, up.full_name),
            organization = COALESCE(u.organization, LEFT(up.organization, 100)),
            role_title = COALESCE(u.role_title, LEFT(up.role, 80))
        FROM user_profiles up
        WHERE up.user_id = u.id
        """
    )

    op.create_table(
        "user_avatars",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "content_type",
            sa.String(length=64),
            server_default=sa.text("'image/webp'"),
            nullable=False,
        ),
        sa.Column("image_bytes", sa.LargeBinary(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )

    op.create_table(
        "notifications",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("link_url", sa.String(length=255), nullable=True),
        sa.Column(
            "is_read",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"], unique=False)
    op.create_index(
        "idx_notifications_user_created",
        "notifications",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_notifications_user_read_created",
        "notifications",
        ["user_id", "is_read", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Drop notifications, user_avatars, and users profile columns."""
    op.drop_index("idx_notifications_user_read_created", table_name="notifications")
    op.drop_index("idx_notifications_user_created", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("user_avatars")

    op.drop_column("users", "avatar_updated_at")
    op.drop_column("users", "website_url")
    op.drop_column("users", "location")
    op.drop_column("users", "organization")
    op.drop_column("users", "role_title")
    op.drop_column("users", "bio")
    op.drop_column("users", "full_name")
