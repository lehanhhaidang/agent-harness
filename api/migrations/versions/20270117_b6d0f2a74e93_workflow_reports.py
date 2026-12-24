"""Workflow runs that report to a conversation when they end."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn

revision = "b6d0f2a74e93"
down_revision = "a5c9e1f63d82"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_runs", sa.Column("report", JSONColumn(), server_default=sa.text("'{}'"), nullable=False))
    op.add_column(
        "workflow_runs", sa.Column("report_pending", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.create_index(
        "ix_workflow_runs_report_pending",
        "workflow_runs",
        ["finished_at"],
        postgresql_where=sa.text("report_pending"),
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_runs_report_pending", table_name="workflow_runs")
    op.drop_column("workflow_runs", "report_pending")
    op.drop_column("workflow_runs", "report")
