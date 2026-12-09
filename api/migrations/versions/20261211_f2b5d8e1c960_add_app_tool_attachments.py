"""add app tool attachments and role modes

Revision ID: f2b5d8e1c960
Revises: e6a9c4d7b153
Create Date: 2026-12-11 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "f2b5d8e1c960"
down_revision: str | Sequence[str] | None = "e6a9c4d7b153"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_tool_attachments",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("tool", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("approver", sa.String(length=32), nullable=False),
        sa.Column("encrypted_settings", models.types.LongText(), nullable=True),
        sa.Column("display_label", sa.String(length=100), nullable=True),
        sa.Column("timeout_seconds", sa.Integer(), nullable=True),
        sa.Column("calls_per_minute", sa.Integer(), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_id"], ["apps.id"], name=op.f("fk_app_tool_attachments_app_id_apps"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_app_tool_attachments_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_tool_attachments")),
        sa.UniqueConstraint("app_id", "tool", name=op.f("uq_app_tool_attachments_app_id_tool")),
    )
    op.create_index(
        op.f("ix_app_tool_attachments_workspace_id"), "app_tool_attachments", ["workspace_id"], unique=False
    )
    op.create_table(
        "app_tool_role_modes",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("attachment_id", models.types.StringUUID(), nullable=False),
        sa.Column("role_id", models.types.StringUUID(), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("condition", models.types.JSONColumn(), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["attachment_id"],
            ["app_tool_attachments.id"],
            name=op.f("fk_app_tool_role_modes_attachment_id_app_tool_attachments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["app_roles.id"], name=op.f("fk_app_tool_role_modes_role_id_app_roles"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_app_tool_role_modes_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_tool_role_modes")),
        sa.UniqueConstraint("attachment_id", "role_id", name=op.f("uq_app_tool_role_modes_attachment_id_role_id")),
    )
    op.create_index(op.f("ix_app_tool_role_modes_role_id"), "app_tool_role_modes", ["role_id"], unique=False)
    op.add_column("apps", sa.Column("max_tool_calls", sa.Integer(), nullable=True))
    op.add_column(
        "messages",
        sa.Column("tool_notices", models.types.JSONColumn(), server_default=sa.text("'[]'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("messages", "tool_notices")
    op.drop_column("apps", "max_tool_calls")
    op.drop_index(op.f("ix_app_tool_role_modes_role_id"), table_name="app_tool_role_modes")
    op.drop_table("app_tool_role_modes")
    op.drop_index(op.f("ix_app_tool_attachments_workspace_id"), table_name="app_tool_attachments")
    op.drop_table("app_tool_attachments")
