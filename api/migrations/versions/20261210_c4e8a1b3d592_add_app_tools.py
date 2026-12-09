"""add app tools and nested runs

Revision ID: c4e8a1b3d592
Revises: b7d2e4f6a815
Create Date: 2026-12-10 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "c4e8a1b3d592"
down_revision: str | Sequence[str] | None = "b7d2e4f6a815"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_tools",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("run_as_role_id", models.types.StringUUID(), nullable=False),
        sa.Column("deployment_id", models.types.StringUUID(), nullable=False),
        sa.Column("end_user_id", models.types.StringUUID(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("description", models.types.LongText(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["app_id"], ["apps.id"], name=op.f("fk_app_tools_app_id_apps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            name=op.f("fk_app_tools_deployment_id_deployments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["end_user_id"], ["end_users.id"], name=op.f("fk_app_tools_end_user_id_end_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["run_as_role_id"],
            ["app_roles.id"],
            name=op.f("fk_app_tools_run_as_role_id_app_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_app_tools_workspace_id_workspaces"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_tools")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f("uq_app_tools_workspace_id_name")),
    )
    op.create_index(op.f("ix_app_tools_app_id"), "app_tools", ["app_id"], unique=False)
    op.add_column("messages", sa.Column("parent_run_id", models.types.StringUUID(), nullable=True))
    op.create_index(op.f("ix_messages_parent_run_id"), "messages", ["parent_run_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_messages_parent_run_id_messages"),
        "messages",
        "messages",
        ["parent_run_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_messages_parent_run_id_messages"), "messages", type_="foreignkey")
    op.drop_index(op.f("ix_messages_parent_run_id"), table_name="messages")
    op.drop_column("messages", "parent_run_id")
    op.drop_index(op.f("ix_app_tools_app_id"), table_name="app_tools")
    op.drop_table("app_tools")
