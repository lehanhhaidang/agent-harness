"""Store how many items left each port of a workflow step."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn

revision = "c9a1d4e6f7b2"
down_revision = "c0e388d4be79"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_node_runs", sa.Column("item_counts", JSONColumn(), server_default="{}", nullable=False))


def downgrade() -> None:
    op.drop_column("workflow_node_runs", "item_counts")
