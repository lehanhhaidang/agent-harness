"""add channel connections (spec P4-08)

Revision ID: d4a6b8c2e913
Revises: c7d1e5a9b384
Create Date: 2026-12-20 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "d4a6b8c2e913"
down_revision: str | Sequence[str] | None = "c7d1e5a9b384"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "channel_connections",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("channel", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("account_id", sa.String(length=128), nullable=False),
        sa.Column("account_name", sa.String(length=255), nullable=False),
        sa.Column("encrypted_credentials", models.types.LongText(), nullable=False),
        sa.Column("account_username", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_channel_connections_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_connections")),
        sa.UniqueConstraint("channel", "account_id", name=op.f("uq_channel_connections_channel_account_id")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f("uq_channel_connections_workspace_id_name")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("channel_connections")
