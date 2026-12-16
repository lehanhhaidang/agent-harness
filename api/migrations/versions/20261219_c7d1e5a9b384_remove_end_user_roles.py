"""remove end-user roles: one prompt per app, one policy per attached tool (spec AC-00)

Written for an empty database: the owner resets it after this change, so no role data is carried over.
Prompt versions of roles are deleted, since they cannot be given to an app without choosing one role. The
downgrade brings the tables back empty.

Revision ID: c7d1e5a9b384
Revises: b2f7d4e8c916
Create Date: 2026-12-19 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "c7d1e5a9b384"
down_revision: str | Sequence[str] | None = "b2f7d4e8c916"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE_TABLES = (
    "knowledge_base_roles",
    "document_roles",
    "app_tool_role_modes",
    "deployment_role_mappings",
    "deployment_api_key_roles",
)


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("apps", sa.Column("draft_prompt", models.types.LongText(), server_default="", nullable=False))
    op.add_column("apps", sa.Column("published_version", sa.Integer(), nullable=True))
    op.alter_column("apps", "draft_prompt", server_default=None)

    op.add_column(
        "app_tool_attachments",
        sa.Column("mode", sa.String(length=32), server_default="approval", nullable=False),
    )
    op.add_column("app_tool_attachments", sa.Column("condition", models.types.JSONColumn(), nullable=True))
    op.alter_column("app_tool_attachments", "mode", server_default=None)

    for table in ROLE_TABLES:
        op.drop_table(table)

    op.execute("DELETE FROM prompt_versions")
    op.drop_column("prompt_versions", "role_id")
    op.add_column("prompt_versions", sa.Column("app_id", models.types.StringUUID(), nullable=False))
    op.create_foreign_key(
        op.f("fk_prompt_versions_app_id_apps"), "prompt_versions", "apps", ["app_id"], ["id"], ondelete="CASCADE"
    )
    op.create_unique_constraint(op.f("uq_prompt_versions_app_id_version"), "prompt_versions", ["app_id", "version"])

    op.drop_column("deployments", "anonymous_role_id")
    op.drop_column("deployments", "roles_claim")
    op.drop_column("deployments", "role_match_mode")
    op.drop_column("app_tools", "run_as_role_id")
    op.drop_column("conversations", "role")
    op.drop_column("messages", "role")
    op.drop_column("messages", "role_ids")
    op.drop_table("app_roles")

    op.execute("UPDATE deployment_api_keys SET identity_mode = 'server_key' WHERE identity_mode = 'fixed_roles'")
    op.execute("UPDATE external_knowledge_apis SET identity_mode = 'id' WHERE identity_mode = 'id_and_roles'")


def downgrade() -> None:
    """Bring the role tables and columns back, empty: roles cannot be rebuilt from what is left. Prompt versions
    and apps used as tools are deleted, since they need a role."""
    uuid = models.types.StringUUID

    def stamps() -> tuple[sa.Column, ...]:
        return (
            sa.Column("id", uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        )

    def workspace_fk(table: str) -> sa.ForeignKeyConstraint:
        return sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{table}_workspace_id_workspaces"), ondelete="CASCADE"
        )

    def role_fk(table: str) -> sa.ForeignKeyConstraint:
        return sa.ForeignKeyConstraint(
            ["role_id"], ["app_roles.id"], name=op.f(f"fk_{table}_role_id_app_roles"), ondelete="CASCADE"
        )

    op.create_table(
        "app_roles",
        sa.Column("workspace_id", uuid(), nullable=False),
        sa.Column("app_id", uuid(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("model_provider", sa.String(length=64), nullable=True),
        sa.Column("model_name", sa.String(length=200), nullable=True),
        sa.Column("draft_prompt", models.types.LongText(), nullable=False),
        sa.Column("published_version", sa.Integer(), nullable=True),
        *stamps(),
        sa.ForeignKeyConstraint(["app_id"], ["apps.id"], name=op.f("fk_app_roles_app_id_apps"), ondelete="CASCADE"),
        workspace_fk("app_roles"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_roles")),
        sa.UniqueConstraint("app_id", "name", name=op.f("uq_app_roles_app_id_name")),
    )
    op.create_index(op.f("ix_app_roles_app_id"), "app_roles", ["app_id"], unique=False)

    op.execute("DELETE FROM prompt_versions")
    op.drop_column("prompt_versions", "app_id")
    op.add_column("prompt_versions", sa.Column("role_id", uuid(), nullable=False))
    op.create_foreign_key(
        op.f("fk_prompt_versions_role_id_app_roles"),
        "prompt_versions",
        "app_roles",
        ["role_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(op.f("uq_prompt_versions_role_id_version"), "prompt_versions", ["role_id", "version"])

    op.add_column(
        "messages",
        sa.Column("role_ids", models.types.JSONColumn(), server_default=sa.text("'[]'"), nullable=False),
    )
    op.add_column("messages", sa.Column("role", sa.String(length=64), server_default="default", nullable=False))
    op.add_column("conversations", sa.Column("role", sa.String(length=64), server_default="default", nullable=False))
    op.add_column(
        "deployments", sa.Column("roles_claim", sa.String(length=255), server_default="roles", nullable=False)
    )
    op.add_column(
        "deployments", sa.Column("role_match_mode", sa.String(length=32), server_default="direct", nullable=False)
    )
    for table, column in (
        ("messages", "role"),
        ("conversations", "role"),
        ("deployments", "roles_claim"),
        ("deployments", "role_match_mode"),
    ):
        op.alter_column(table, column, server_default=None)
    op.add_column("deployments", sa.Column("anonymous_role_id", uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_deployments_anonymous_role_id_app_roles"),
        "deployments",
        "app_roles",
        ["anonymous_role_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(op.f("ix_deployments_anonymous_role_id"), "deployments", ["anonymous_role_id"], unique=False)

    op.execute("DELETE FROM app_tools")
    op.add_column("app_tools", sa.Column("run_as_role_id", uuid(), nullable=False))
    op.create_foreign_key(
        op.f("fk_app_tools_run_as_role_id_app_roles"),
        "app_tools",
        "app_roles",
        ["run_as_role_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.create_table(
        "app_tool_role_modes",
        sa.Column("workspace_id", uuid(), nullable=False),
        sa.Column("attachment_id", uuid(), nullable=False),
        sa.Column("role_id", uuid(), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("condition", models.types.JSONColumn(), nullable=True),
        *stamps(),
        sa.ForeignKeyConstraint(
            ["attachment_id"],
            ["app_tool_attachments.id"],
            name=op.f("fk_app_tool_role_modes_attachment_id_app_tool_attachments"),
            ondelete="CASCADE",
        ),
        role_fk("app_tool_role_modes"),
        workspace_fk("app_tool_role_modes"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_tool_role_modes")),
        sa.UniqueConstraint("attachment_id", "role_id", name=op.f("uq_app_tool_role_modes_attachment_id_role_id")),
    )
    op.create_index(op.f("ix_app_tool_role_modes_role_id"), "app_tool_role_modes", ["role_id"], unique=False)
    op.drop_column("app_tool_attachments", "condition")
    op.drop_column("app_tool_attachments", "mode")

    op.create_table(
        "deployment_api_key_roles",
        sa.Column("workspace_id", uuid(), nullable=False),
        sa.Column("api_key_id", uuid(), nullable=False),
        sa.Column("role_id", uuid(), nullable=False),
        *stamps(),
        sa.ForeignKeyConstraint(
            ["api_key_id"],
            ["deployment_api_keys.id"],
            name=op.f("fk_deployment_api_key_roles_api_key_id_deployment_api_keys"),
            ondelete="CASCADE",
        ),
        role_fk("deployment_api_key_roles"),
        workspace_fk("deployment_api_key_roles"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_api_key_roles")),
        sa.UniqueConstraint("api_key_id", "role_id", name=op.f("uq_deployment_api_key_roles_api_key_id_role_id")),
    )
    op.create_index(op.f("ix_deployment_api_key_roles_role_id"), "deployment_api_key_roles", ["role_id"], unique=False)

    op.create_table(
        "knowledge_base_roles",
        sa.Column("workspace_id", uuid(), nullable=False),
        sa.Column("knowledge_base_id", uuid(), nullable=False),
        sa.Column("role_id", uuid(), nullable=False),
        *stamps(),
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            name=op.f("fk_knowledge_base_roles_knowledge_base_id_knowledge_bases"),
            ondelete="CASCADE",
        ),
        role_fk("knowledge_base_roles"),
        workspace_fk("knowledge_base_roles"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_base_roles")),
        sa.UniqueConstraint(
            "knowledge_base_id", "role_id", name=op.f("uq_knowledge_base_roles_knowledge_base_id_role_id")
        ),
    )
    op.create_index(op.f("ix_knowledge_base_roles_role_id"), "knowledge_base_roles", ["role_id"], unique=False)

    op.create_table(
        "deployment_role_mappings",
        sa.Column("workspace_id", uuid(), nullable=False),
        sa.Column("app_id", uuid(), nullable=False),
        sa.Column("deployment_id", uuid(), nullable=False),
        sa.Column("external_role", sa.String(length=128), nullable=False),
        sa.Column("role_id", uuid(), nullable=False),
        *stamps(),
        sa.ForeignKeyConstraint(
            ["app_id"], ["apps.id"], name=op.f("fk_deployment_role_mappings_app_id_apps"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployments.id"],
            name=op.f("fk_deployment_role_mappings_deployment_id_deployments"),
            ondelete="CASCADE",
        ),
        role_fk("deployment_role_mappings"),
        workspace_fk("deployment_role_mappings"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_role_mappings")),
        sa.UniqueConstraint(
            "workspace_id",
            "deployment_id",
            "external_role",
            name=op.f("uq_deployment_role_mappings_workspace_id_deployment_id__d508"),
        ),
    )
    op.create_index(op.f("ix_deployment_role_mappings_role_id"), "deployment_role_mappings", ["role_id"], unique=False)

    op.create_table(
        "document_roles",
        sa.Column("workspace_id", uuid(), nullable=False),
        sa.Column("knowledge_base_id", uuid(), nullable=False),
        sa.Column("document_id", uuid(), nullable=False),
        sa.Column("role_id", uuid(), nullable=False),
        *stamps(),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], name=op.f("fk_document_roles_document_id_documents"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            name=op.f("fk_document_roles_knowledge_base_id_knowledge_bases"),
            ondelete="CASCADE",
        ),
        role_fk("document_roles"),
        workspace_fk("document_roles"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_roles")),
        sa.UniqueConstraint("document_id", "role_id", name=op.f("uq_document_roles_document_id_role_id")),
    )
    op.create_index(op.f("ix_document_roles_role_id"), "document_roles", ["role_id"], unique=False)
    op.create_index(op.f("ix_document_roles_knowledge_base_id"), "document_roles", ["knowledge_base_id"], unique=False)

    op.drop_column("apps", "published_version")
    op.drop_column("apps", "draft_prompt")
    op.execute("UPDATE deployment_api_keys SET identity_mode = 'fixed_roles' WHERE identity_mode = 'server_key'")
    op.execute("UPDATE external_knowledge_apis SET identity_mode = 'id_and_roles' WHERE identity_mode = 'id'")
