"""The secret part of a workflow's public form address."""

import sqlalchemy as sa
from alembic import op

revision = "a4c6e1b87d52"
down_revision = "f7a2d8c41b63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflows", sa.Column("form_token", sa.String(64), nullable=True))
    op.create_unique_constraint(op.f("uq_workflows_form_token"), "workflows", ["form_token"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_workflows_form_token"), "workflows", type_="unique")
    op.execute("DELETE FROM workflow_runs WHERE trigger = 'form'")
    op.drop_column("workflows", "form_token")
