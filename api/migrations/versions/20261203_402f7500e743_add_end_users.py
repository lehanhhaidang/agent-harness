"""add end users

Revision ID: 402f7500e743
Revises: e65ff54ced15
Create Date: 2026-12-03 04:00:39.553229

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import models.types


# revision identifiers, used by Alembic.
revision: str = '402f7500e743'
down_revision: Union[str, Sequence[str], None] = 'e65ff54ced15'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('end_users',
    sa.Column('workspace_id', models.types.StringUUID(), nullable=False),
    sa.Column('app_id', models.types.StringUUID(), nullable=False),
    sa.Column('subject', sa.String(length=255), nullable=False),
    sa.Column('is_anonymous', sa.Boolean(), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', models.types.StringUUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['app_id'], ['apps.id'], name=op.f('fk_end_users_app_id_apps'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_end_users_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_end_users')),
    sa.UniqueConstraint('app_id', 'subject', name=op.f('uq_end_users_app_id_subject'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('end_users')
