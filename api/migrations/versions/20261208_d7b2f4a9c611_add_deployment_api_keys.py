"""add deployment api keys and their roles

Revision ID: d7b2f4a9c611
Revises: c4e8a17b3f90
Create Date: 2026-12-08 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "d7b2f4a9c611"
down_revision: str | Sequence[str] | None = "c4e8a17b3f90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "deployment_api_keys",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("deployment_id", models.types.StringUUID(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("identity_mode", sa.String(length=32), nullable=False),
        sa.Column("key_prefix", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["app_id"], ["apps.id"], name=op.f("fk_deployment_api_keys_app_id_apps"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            name=op.f("fk_deployment_api_keys_deployment_id_deployments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_deployment_api_keys_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_api_keys")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_deployment_api_keys_key_hash")),
    )
    op.create_index(
        op.f("ix_deployment_api_keys_deployment_id"), "deployment_api_keys", ["deployment_id"], unique=False
    )
    op.create_table(
        "deployment_api_key_roles",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("api_key_id", models.types.StringUUID(), nullable=False),
        sa.Column("role_id", models.types.StringUUID(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["api_key_id"],
            ["deployment_api_keys.id"],
            name=op.f("fk_deployment_api_key_roles_api_key_id_deployment_api_keys"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["app_roles.id"], name=op.f("fk_deployment_api_key_roles_role_id_app_roles"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_deployment_api_key_roles_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_api_key_roles")),
        sa.UniqueConstraint("api_key_id", "role_id", name=op.f("uq_deployment_api_key_roles_api_key_id_role_id")),
    )
    op.create_index(
        op.f("ix_deployment_api_key_roles_role_id"), "deployment_api_key_roles", ["role_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_deployment_api_key_roles_role_id"), table_name="deployment_api_key_roles")
    op.drop_table("deployment_api_key_roles")
    op.drop_index(op.f("ix_deployment_api_keys_deployment_id"), table_name="deployment_api_keys")
    op.drop_table("deployment_api_keys")
