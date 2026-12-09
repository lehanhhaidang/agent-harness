"""add code sandbox settings

Revision ID: e6a9c4d7b153
Revises: d8f3b6c2e794
Create Date: 2026-12-11 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "e6a9c4d7b153"
down_revision: str | Sequence[str] | None = "d8f3b6c2e794"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "code_sandbox_settings",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("memory_mb", sa.Integer(), nullable=False),
        sa.Column("output_chars", sa.Integer(), nullable=False),
        sa.Column("internet_access", sa.Boolean(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_code_sandbox_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_code_sandbox_settings")),
        sa.UniqueConstraint("workspace_id", name=op.f("uq_code_sandbox_settings_workspace_id")),
    )


def downgrade() -> None:
    op.drop_table("code_sandbox_settings")
