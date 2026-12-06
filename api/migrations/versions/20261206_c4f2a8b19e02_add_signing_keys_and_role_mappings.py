"""add signing keys and role mappings

Revision ID: c4f2a8b19e02
Revises: a1d9e4f8c201
Create Date: 2026-12-06 22:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "c4f2a8b19e02"
down_revision: str | Sequence[str] | None = "a1d9e4f8c201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEPLOYMENTS = sa.table(
    "deployments",
    sa.column("id", models.types.StringUUID()),
    sa.column("roles_claim", sa.String(255)),
    sa.column("role_match_mode", sa.String(32)),
)


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        "deployments",
        "roles_claim",
        existing_type=sa.String(length=64),
        type_=sa.String(length=255),
        existing_nullable=False,
    )
    op.add_column("deployments", sa.Column("role_match_mode", sa.String(length=32), nullable=True))
    op.get_bind().execute(sa.update(_DEPLOYMENTS).values(role_match_mode="direct"))
    op.alter_column("deployments", "role_match_mode", existing_type=sa.String(length=32), nullable=False)

    op.create_table(
        "deployment_signing_keys",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("deployment_id", models.types.StringUUID(), nullable=False),
        sa.Column("kid", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=False),
        sa.Column("jwk_thumbprint", sa.String(length=64), nullable=False),
        sa.Column("public_jwk", models.types.JSONColumn(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_id"],
            ["apps.id"],
            name=op.f("fk_deployment_signing_keys_app_id_apps"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            name=op.f("fk_deployment_signing_keys_deployment_id_deployments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_deployment_signing_keys_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_signing_keys")),
        sa.UniqueConstraint(
            "workspace_id",
            "deployment_id",
            "jwk_thumbprint",
            name=op.f("uq_deployment_signing_keys_workspace_id_deployment_id_jwk_thumbprint"),
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "deployment_id",
            "kid",
            name=op.f("uq_deployment_signing_keys_workspace_id_deployment_id_kid"),
        ),
    )

    op.create_table(
        "deployment_role_mappings",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("deployment_id", models.types.StringUUID(), nullable=False),
        sa.Column("external_role", sa.String(length=128), nullable=False),
        sa.Column("role_id", models.types.StringUUID(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_id"],
            ["apps.id"],
            name=op.f("fk_deployment_role_mappings_app_id_apps"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            name=op.f("fk_deployment_role_mappings_deployment_id_deployments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["app_roles.id"],
            name=op.f("fk_deployment_role_mappings_role_id_app_roles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_deployment_role_mappings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_role_mappings")),
        sa.UniqueConstraint(
            "workspace_id",
            "deployment_id",
            "external_role",
            name=op.f("uq_deployment_role_mappings_workspace_id_deployment_id_external_role"),
        ),
    )
    op.create_index(
        op.f("ix_deployment_role_mappings_role_id"),
        "deployment_role_mappings",
        ["role_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_deployment_role_mappings_role_id"), table_name="deployment_role_mappings")
    op.drop_table("deployment_role_mappings")
    op.drop_table("deployment_signing_keys")
    op.drop_column("deployments", "role_match_mode")

    conn = op.get_bind()
    for row in conn.execute(sa.select(_DEPLOYMENTS.c.id, _DEPLOYMENTS.c.roles_claim)).all():
        if len(row.roles_claim) > 64:
            conn.execute(
                sa.update(_DEPLOYMENTS).where(_DEPLOYMENTS.c.id == row.id).values(roles_claim=row.roles_claim[:64])
            )
    op.alter_column(
        "deployments",
        "roles_claim",
        existing_type=sa.String(length=255),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
