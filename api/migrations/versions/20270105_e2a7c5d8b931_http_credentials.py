"""Saved credentials for the HTTP requests of workflows."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn

revision = "e2a7c5d8b931"
down_revision = "e2a7c4f90b36"
branch_labels = None
depends_on = None

TABLE = "http_credentials"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("allowed_hosts", JSONColumn(), nullable=False),
        sa.Column("encrypted_values", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{TABLE}_workspace_id_workspaces"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f(f"uq_{TABLE}_workspace_id_name")),
    )


def downgrade() -> None:
    op.drop_table(TABLE)
