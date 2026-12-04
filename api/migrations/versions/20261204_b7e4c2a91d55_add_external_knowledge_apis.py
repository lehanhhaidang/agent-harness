"""add external knowledge apis

Revision ID: b7e4c2a91d55
Revises: 6aaa61895324
Create Date: 2026-12-04 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "b7e4c2a91d55"
down_revision: str | Sequence[str] | None = "6aaa61895324"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "external_knowledge_apis",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("endpoint", sa.String(length=2048), nullable=False),
        sa.Column("encrypted_api_key", models.types.LongText(), nullable=False),
        sa.Column("identity_mode", sa.String(32), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("created_by", models.types.StringUUID(), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["accounts.id"],
            name=op.f("fk_external_knowledge_apis_created_by_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_external_knowledge_apis_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_knowledge_apis")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f("uq_external_knowledge_apis_workspace_id_name")),
    )
    op.add_column("knowledge_bases", sa.Column("external_api_id", models.types.StringUUID(), nullable=True))
    op.add_column("knowledge_bases", sa.Column("external_knowledge_id", sa.String(length=512), nullable=True))
    op.create_index(
        op.f("ix_knowledge_bases_external_api_id"), "knowledge_bases", ["external_api_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_knowledge_bases_external_api_id_external_knowledge_apis"),
        "knowledge_bases",
        "external_knowledge_apis",
        ["external_api_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("fk_knowledge_bases_external_api_id_external_knowledge_apis"), "knowledge_bases", type_="foreignkey"
    )
    op.drop_index(op.f("ix_knowledge_bases_external_api_id"), table_name="knowledge_bases")
    op.drop_column("knowledge_bases", "external_knowledge_id")
    op.drop_column("knowledge_bases", "external_api_id")
    op.drop_table("external_knowledge_apis")
