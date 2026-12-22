"""Remember failed workflow runs whose error handlers have not been started yet."""

import sqlalchemy as sa
from alembic import op

revision = "e5c3f9b26d47"
down_revision = "d4b2e8a15c36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_runs", sa.Column("notify_pending", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("workflow_runs", "notify_pending", server_default=None)
    op.create_index(
        "ix_workflow_runs_notify_pending", "workflow_runs", ["finished_at"], postgresql_where=sa.text("notify_pending")
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_runs_notify_pending", table_name="workflow_runs")
    op.drop_column("workflow_runs", "notify_pending")
