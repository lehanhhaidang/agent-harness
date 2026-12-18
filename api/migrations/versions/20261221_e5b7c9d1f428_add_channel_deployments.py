"""add channel deployments and seen chats (spec P4-12)

Revision ID: e5b7c9d1f428
Revises: d4a6b8c2e913
Create Date: 2026-12-21 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "e5b7c9d1f428"
down_revision: str | Sequence[str] | None = "d4a6b8c2e913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("deployments", sa.Column("connection_id", models.types.StringUUID(), nullable=True))
    op.add_column(
        "deployments",
        sa.Column("channel_settings", models.types.JSONColumn(), server_default="{}", nullable=False),
    )
    op.create_foreign_key(
        op.f("fk_deployments_connection_id_channel_connections"),
        "deployments",
        "channel_connections",
        ["connection_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "uq_deployments_connection_id",
        "deployments",
        ["connection_id"],
        unique=True,
        postgresql_where=sa.text("connection_id IS NOT NULL"),
    )

    op.create_table(
        "channel_seen_chats",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("connection_id", models.types.StringUUID(), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_channel_seen_chats_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["channel_connections.id"],
            name=op.f("fk_channel_seen_chats_connection_id_channel_connections"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_seen_chats")),
        sa.UniqueConstraint("connection_id", "chat_id", name=op.f("uq_channel_seen_chats_connection_id_chat_id")),
    )
    op.create_index("ix_channel_seen_chats_ws_conn", "channel_seen_chats", ["workspace_id", "connection_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_channel_seen_chats_ws_conn", table_name="channel_seen_chats")
    op.drop_table("channel_seen_chats")
    op.drop_index("uq_deployments_connection_id", table_name="deployments")
    op.drop_constraint(
        op.f("fk_deployments_connection_id_channel_connections"), "deployments", type_="foreignkey"
    )
    op.drop_column("deployments", "channel_settings")
    op.drop_column("deployments", "connection_id")
