"""Questions of a workflow to the person chatting."""

import sqlalchemy as sa
from alembic import op

from models.types import StringUUID

revision = "a9e4c2d7f851"
down_revision = "f3a8d6b1c752"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_requests", sa.Column("conversation_id", StringUUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_workflow_requests_conversation_id_conversations"),
        "workflow_requests",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_workflow_requests_conversation_id"), "workflow_requests", ["conversation_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_workflow_requests_conversation_id"), table_name="workflow_requests")
    op.drop_constraint(
        op.f("fk_workflow_requests_conversation_id_conversations"), "workflow_requests", type_="foreignkey"
    )
    op.drop_column("workflow_requests", "conversation_id")
