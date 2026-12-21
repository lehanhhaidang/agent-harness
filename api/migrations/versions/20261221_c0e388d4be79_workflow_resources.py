"""Add workspace files, typed tables, item claims and import receipts."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn, StringUUID

revision = "c0e388d4be79"
down_revision = "b8f19c3d25e6"
branch_labels = None
depends_on = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", StringUUID(), primary_key=True),
        sa.Column("workspace_id", StringUUID(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.add_column("workflows", sa.Column("import_request", StringUUID(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_workflows_workspace_id_import_request"), "workflows", ["workspace_id", "import_request"]
    )
    op.add_column("workflows", sa.Column("import_digest", sa.String(64), nullable=True))
    op.create_table(
        "workflow_files",
        *_base(),
        sa.Column("run_id", StringUUID(), nullable=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(128), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "workflow_tables",
        *_base(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("definition", JSONColumn(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("workspace_id", "name"),
    )
    op.create_table(
        "workflow_table_rows",
        *_base(),
        sa.Column("table_id", StringUUID(), sa.ForeignKey("workflow_tables.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_key", sa.String(64), nullable=False),
        sa.Column("data", JSONColumn(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.UniqueConstraint("table_id", "business_key"),
    )
    op.create_table(
        "workflow_claims",
        *_base(),
        sa.Column("workflow_id", StringUUID(), sa.ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("node", sa.String(100), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("run_id", StringUUID(), nullable=False, index=True),
        sa.Column("state", sa.String(20), nullable=False),
        sa.UniqueConstraint("workflow_id", "digest"),
    )


def downgrade() -> None:
    for table in ("workflow_claims", "workflow_table_rows", "workflow_tables", "workflow_files"):
        op.drop_table(table)
    op.drop_column("workflows", "import_digest")
    op.drop_constraint(op.f("uq_workflows_workspace_id_import_request"), "workflows", type_="unique")
    op.drop_column("workflows", "import_request")
