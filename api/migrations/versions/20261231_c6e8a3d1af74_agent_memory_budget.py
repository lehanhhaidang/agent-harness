"""How much earlier conversation an agent's prompt carries, and the context windows admins entered."""

import sqlalchemy as sa
from alembic import op

revision = "c6e8a3d1af74"
down_revision = "b5d7f2c98e63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("apps", sa.Column("memory_tokens", sa.Integer(), server_default="32000", nullable=False))
    op.create_table(
        "model_context_windows",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_model_context_windows_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_context_windows")),
        sa.UniqueConstraint(
            "workspace_id", "provider", "model", name=op.f("uq_model_context_windows_workspace_id_provider_model")
        ),
    )


def downgrade() -> None:
    op.drop_table("model_context_windows")
    op.drop_column("apps", "memory_tokens")
