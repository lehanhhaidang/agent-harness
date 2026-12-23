"""Knowledge graph settings and build states. The graph itself lives in the `knowledge_graph` schema, whose tables
the graph engine creates."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import SchemaItem

from models.types import JSONColumn

revision = "e2a7c4f90b36"
down_revision = "f4b8e1a7c653"
branch_labels = None
depends_on = None

GRAPHS = "knowledge_graphs"
DOCUMENTS = "document_graphs"
SCHEMA = "knowledge_graph"


def _owned(table: str) -> list[SchemaItem]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{table}_workspace_id_workspaces"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            name=op.f(f"fk_{table}_knowledge_base_id_knowledge_bases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def upgrade() -> None:
    op.create_table(
        GRAPHS,
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("knowledge_base_id", sa.Uuid(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("guidance", sa.Text(), nullable=False),
        *_owned(GRAPHS),
        sa.UniqueConstraint("knowledge_base_id", name=op.f(f"uq_{GRAPHS}_knowledge_base_id")),
    )
    op.create_table(
        DOCUMENTS,
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("knowledge_base_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("indexed_version", sa.String(length=64), nullable=False),
        sa.Column("settings_version", sa.String(length=64), nullable=False),
        sa.Column("segment_ids", JSONColumn(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        *_owned(DOCUMENTS),
        sa.UniqueConstraint("document_id", name=op.f(f"uq_{DOCUMENTS}_document_id")),
    )
    op.create_index(op.f(f"ix_{DOCUMENTS}_knowledge_base_id"), DOCUMENTS, ["knowledge_base_id"])
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")


def downgrade() -> None:
    op.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    op.drop_table(DOCUMENTS)
    op.drop_table(GRAPHS)
