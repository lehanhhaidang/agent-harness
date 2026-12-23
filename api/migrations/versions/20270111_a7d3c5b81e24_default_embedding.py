"""The embedding model new knowledge bases of a workspace start with."""

import sqlalchemy as sa
from alembic import op

revision = "a7d3c5b81e24"
down_revision = "f2a9c4e71b06"
branch_labels = None
depends_on = None

TABLE = "workspace_default_embeddings"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{TABLE}_workspace_id_workspaces"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("workspace_id", name=op.f(f"uq_{TABLE}_workspace_id")),
    )


def downgrade() -> None:
    op.drop_table(TABLE)
