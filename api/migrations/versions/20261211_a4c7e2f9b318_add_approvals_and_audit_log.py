"""add approvals, tool executions, and the audit log

Revision ID: a4c7e2f9b318
Revises: f2b5d8e1c960
Create Date: 2026-12-10 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "a4c7e2f9b318"
down_revision: str | Sequence[str] | None = "f2b5d8e1c960"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("app_tool_attachments", sa.Column("approval_timeout_seconds", sa.Integer(), nullable=True))
    op.add_column(
        "app_tool_attachments",
        sa.Column("on_approval_timeout", sa.String(length=32), server_default="reject", nullable=False),
    )
    op.create_table(
        "run_states",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("run_id", models.types.StringUUID(), nullable=False),
        sa.Column("pause", sa.Integer(), nullable=False),
        sa.Column("agent_state", models.types.JSONColumn(), nullable=False),
        sa.Column("system_prompt", models.types.LongText(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("show_sources", sa.Boolean(), nullable=False),
        sa.Column("resume_queued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["messages.id"], name=op.f("fk_run_states_run_id_messages"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_run_states_workspace_id_workspaces"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_states")),
        sa.UniqueConstraint("run_id", name=op.f("uq_run_states_run_id")),
    )
    op.create_index("ix_run_states_resume_queued_at", "run_states", ["resume_queued_at"], unique=False)
    op.create_table(
        "approval_requests",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("run_id", models.types.StringUUID(), nullable=False),
        sa.Column("conversation_id", models.types.StringUUID(), nullable=False),
        sa.Column("end_user_id", models.types.StringUUID(), nullable=False),
        sa.Column("pause", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.String(length=255), nullable=False),
        sa.Column("tool", sa.String(length=128), nullable=False),
        sa.Column("arguments", models.types.JSONColumn(), nullable=False),
        sa.Column("arguments_hash", sa.String(length=64), nullable=False),
        sa.Column("approver", sa.String(length=32), nullable=False),
        sa.Column("on_timeout", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("decided_by", sa.String(length=64), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", models.types.LongText(), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["app_id"], ["apps.id"], name=op.f("fk_approval_requests_app_id_apps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], name=op.f("fk_approval_requests_conversation_id_conversations"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["end_user_id"], ["end_users.id"], name=op.f("fk_approval_requests_end_user_id_end_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["messages.id"], name=op.f("fk_approval_requests_run_id_messages"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_approval_requests_workspace_id_workspaces"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_requests")),
        sa.UniqueConstraint("run_id", "pause", "call_id", name=op.f("uq_approval_requests_run_id_pause_call_id")),
    )
    op.create_index(
        op.f("ix_approval_requests_conversation_id"), "approval_requests", ["conversation_id"], unique=False
    )
    op.create_index(
        "ix_approval_requests_workspace_status_created",
        "approval_requests",
        ["workspace_id", "status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_approval_requests_status_expires", "approval_requests", ["status", "expires_at"], unique=False
    )
    op.create_table(
        "tool_executions",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("run_id", models.types.StringUUID(), nullable=False),
        sa.Column("key", sa.String(length=255), nullable=False),
        sa.Column("tool", sa.String(length=128), nullable=False),
        sa.Column("arguments_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("result", models.types.LongText(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("sources", models.types.JSONColumn(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["messages.id"], name=op.f("fk_tool_executions_run_id_messages"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_tool_executions_workspace_id_workspaces"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_executions")),
        sa.UniqueConstraint("key", name=op.f("uq_tool_executions_key")),
    )
    op.create_index(op.f("ix_tool_executions_run_id"), "tool_executions", ["run_id"], unique=False)
    op.create_table(
        "audit_events",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("actor", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column("app_id", models.types.StringUUID(), nullable=True),
        sa.Column("run_id", models.types.StringUUID(), nullable=True),
        sa.Column("tool", sa.String(length=128), nullable=True),
        sa.Column("arguments", models.types.JSONColumn(), nullable=True),
        sa.Column("arguments_hash", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("details", models.types.JSONColumn(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_audit_events_workspace_id_workspaces"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index(
        "ix_audit_events_workspace_created", "audit_events", ["workspace_id", "created_at", "id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_audit_events_workspace_created", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index(op.f("ix_tool_executions_run_id"), table_name="tool_executions")
    op.drop_table("tool_executions")
    op.drop_index("ix_approval_requests_status_expires", table_name="approval_requests")
    op.drop_index("ix_approval_requests_workspace_status_created", table_name="approval_requests")
    op.drop_index(op.f("ix_approval_requests_conversation_id"), table_name="approval_requests")
    op.drop_table("approval_requests")
    op.drop_index("ix_run_states_resume_queued_at", table_name="run_states")
    op.drop_table("run_states")
    op.drop_column("app_tool_attachments", "on_approval_timeout")
    op.drop_column("app_tool_attachments", "approval_timeout_seconds")
