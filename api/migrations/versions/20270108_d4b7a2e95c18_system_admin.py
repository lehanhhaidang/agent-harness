"""The system admin, settings of the installation, and locked workspaces."""

import sqlalchemy as sa
from alembic import op

import models.types

revision = "d4b7a2e95c18"
down_revision = "c8e1f4a92b75"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("is_system_admin", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("workspaces", sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "system_settings",
        sa.Column("section", sa.String(length=32), nullable=False),
        sa.Column("value", models.types.JSONColumn(), nullable=False),
        sa.Column("updated_by", models.types.StringUUID(), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["accounts.id"], name=op.f("fk_system_settings_updated_by_accounts"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_system_settings")),
        sa.UniqueConstraint("section", name=op.f("uq_system_settings_section")),
    )
    # Whoever ran the first-time setup is the operator.
    op.execute(
        """
        UPDATE accounts SET is_system_admin = true
        WHERE id IN (
            SELECT m.account_id FROM workspace_members m
            JOIN setup_state s ON s.workspace_id = m.workspace_id
            WHERE m.role = 'owner'
        )
        """
    )


def downgrade() -> None:
    op.drop_table("system_settings")
    op.drop_column("workspaces", "locked_at")
    op.drop_column("accounts", "is_system_admin")
