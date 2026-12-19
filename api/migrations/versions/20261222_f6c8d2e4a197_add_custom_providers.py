"""add custom_providers table (spec P5-later-01)

Revision ID: f6c8d2e4a197
Revises: e5b7c9d1f428
Create Date: 2026-12-22 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "f6c8d2e4a197"
down_revision: str | Sequence[str] | None = "e5b7c9d1f428"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "custom_providers",
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("slug", sa.String(length=48), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("base_url", sa.String(length=2048), nullable=False),
        sa.Column("encrypted_api_key", models.types.LongText(), nullable=True),
        sa.Column("models", models.types.JSONColumn(), server_default="[]", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_custom_providers_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_custom_providers")),
        sa.UniqueConstraint("workspace_id", "slug", name=op.f("uq_custom_providers_workspace_id_slug")),
    )
    op.add_column(
        "provider_credentials",
        sa.Column("added_models", models.types.JSONColumn(), server_default="[]", nullable=False),
    )
    op.add_column(
        "provider_credentials",
        sa.Column("removed_models", models.types.JSONColumn(), server_default="[]", nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("provider_credentials", "removed_models")
    op.drop_column("provider_credentials", "added_models")
    op.drop_table("custom_providers")
