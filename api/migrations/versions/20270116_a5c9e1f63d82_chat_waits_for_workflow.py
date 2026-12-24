"""Chat runs that wait for a workflow run."""

import sqlalchemy as sa
from alembic import op

from models.types import StringUUID

revision = "a5c9e1f63d82"
down_revision = "f4b8d0e52c71"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("input_requests", sa.Column("waiting_on", StringUUID(), nullable=True))
    op.create_index(op.f("ix_input_requests_waiting_on"), "input_requests", ["waiting_on"])


def downgrade() -> None:
    op.drop_index(op.f("ix_input_requests_waiting_on"), table_name="input_requests")
    op.drop_column("input_requests", "waiting_on")
