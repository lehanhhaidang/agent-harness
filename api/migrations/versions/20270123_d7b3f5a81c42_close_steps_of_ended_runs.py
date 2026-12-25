"""Close the steps and questions that ended workflow runs left open."""

import sqlalchemy as sa
from alembic import op

revision = "d7b3f5a81c42"
down_revision = "c4d9e1a6b375"
branch_labels = None
depends_on = None

ENDED = "r.status IN ('succeeded', 'failed', 'stopped', 'skipped')"


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE workflow_node_runs AS n SET status = 'stopped', wake_at = NULL, "
            "finished_at = coalesce(r.finished_at, now()) FROM workflow_runs AS r "
            f"WHERE r.id = n.run_id AND n.status IN ('running', 'waiting') AND {ENDED}"
        )
    )
    op.execute(
        sa.text(
            "UPDATE workflow_node_attempts AS a SET status = 'stopped', finished_at = coalesce(r.finished_at, now()) "
            f"FROM workflow_runs AS r WHERE r.id = a.run_id AND a.finished_at IS NULL AND {ENDED}"
        )
    )
    op.execute(
        sa.text(
            "UPDATE workflow_requests AS q SET status = 'cancelled', decided_by = 'run_ended', decided_at = now() "
            f"FROM workflow_runs AS r WHERE r.id = q.run_id AND q.status = 'pending' AND {ENDED}"
        )
    )


def downgrade() -> None:
    # Older versions do not know this status.
    for table in ("workflow_node_runs", "workflow_node_attempts"):
        op.execute(sa.text(f"UPDATE {table} SET status = 'failed' WHERE status = 'stopped'"))
