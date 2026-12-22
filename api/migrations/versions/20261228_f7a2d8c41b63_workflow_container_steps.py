"""Room for the keys of steps inside a container, `<container>:<number>:<node>`."""

import sqlalchemy as sa
from alembic import op

revision = "f7a2d8c41b63"
down_revision = "e5c3f9b26d47"
branch_labels = None
depends_on = None

BEFORE = {"workflow_node_runs": 40, "workflow_node_attempts": 40, "workflow_requests": 64}


def upgrade() -> None:
    for table, length in BEFORE.items():
        op.alter_column(table, "node_key", existing_type=sa.String(length), type_=sa.String(100))


def downgrade() -> None:
    for table, length in BEFORE.items():
        op.execute(sa.text(f"DELETE FROM {table} WHERE length(node_key) > {length}"))  # noqa: S608 - fixed names
        op.alter_column(table, "node_key", existing_type=sa.String(100), type_=sa.String(length))
