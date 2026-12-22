"""Record which draft produced each workflow step result, so that tests can use it again."""

import sqlalchemy as sa
from alembic import op

revision = "d4b2e8a15c36"
down_revision = "c9a1d4e6f7b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_node_runs", sa.Column("signature", sa.String(64)))


def downgrade() -> None:
    op.drop_column("workflow_node_runs", "signature")
