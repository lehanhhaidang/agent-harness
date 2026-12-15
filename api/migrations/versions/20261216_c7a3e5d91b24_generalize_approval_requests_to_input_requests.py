"""generalize approval requests into input requests (spec P4-01)

Renames `approval_requests` to `input_requests`, with its constraints and indexes, and adds the columns a question
needs. Existing rows become approvals asked by the tool policy.

Revision ID: c7a3e5d91b24
Revises: e9c4a2b71058
Create Date: 2026-12-16 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "c7a3e5d91b24"
down_revision: str | Sequence[str] | None = "e9c4a2b71058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD, NEW = "approval_requests", "input_requests"
CONSTRAINTS = (
    "pk_{}",
    "uq_{}_run_id_pause_call_id",
    "fk_{}_app_id_apps",
    "fk_{}_conversation_id_conversations",
    "fk_{}_end_user_id_end_users",
    "fk_{}_run_id_messages",
    "fk_{}_workspace_id_workspaces",
)
INDEXES = ("ix_{}_conversation_id", "ix_{}_workspace_status_created", "ix_{}_status_expires")


def _rename(table_from: str, table_to: str) -> None:
    """Renames the table with its constraint and index names, which follow the naming convention."""
    if op.get_bind().dialect.name != "postgresql":
        raise NotImplementedError("Renaming constraints is written for PostgreSQL, the only tested database.")
    op.rename_table(table_from, table_to)
    for name in CONSTRAINTS:
        op.execute(f"ALTER TABLE {table_to} RENAME CONSTRAINT {name.format(table_from)} TO {name.format(table_to)}")
    for name in INDEXES:
        op.execute(f"ALTER INDEX {name.format(table_from)} RENAME TO {name.format(table_to)}")


def upgrade() -> None:
    """Upgrade schema."""
    _rename(OLD, NEW)
    op.add_column(NEW, sa.Column("kind", sa.String(32), server_default="approval", nullable=False))
    op.add_column(NEW, sa.Column("asker", sa.String(32), server_default="policy", nullable=False))
    op.add_column(NEW, sa.Column("message", models.types.LongText(), nullable=True))
    op.add_column(
        NEW, sa.Column("request", models.types.JSONColumn(), server_default=sa.text("'{}'"), nullable=False)
    )
    op.add_column(NEW, sa.Column("answer", models.types.JSONColumn(), nullable=True))


def downgrade() -> None:
    """Downgrade schema. Questions have no place in the old table, so they are deleted."""
    op.execute(f"DELETE FROM {NEW} WHERE kind <> 'approval'")
    for column in ("answer", "request", "message", "asker", "kind"):
        op.drop_column(NEW, column)
    _rename(NEW, OLD)
