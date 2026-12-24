"""An index for the conversations of one agent, last active first."""

from alembic import op

revision = "c4e8b1d7f390"
down_revision = "a7d3c5b81e24"
branch_labels = None
depends_on = None

INDEX = "ix_conversations_workspace_app_updated"


def upgrade() -> None:
    op.create_index(INDEX, "conversations", ["workspace_id", "app_id", "updated_at", "id"])


def downgrade() -> None:
    op.drop_index(INDEX, table_name="conversations")
