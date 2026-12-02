"""add apps roles and prompt versions

Revision ID: e65ff54ced15
Revises: 3607a52cb8c9
Create Date: 2026-12-03 03:52:00.698540

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import models.types


# revision identifiers, used by Alembic.
revision: str = 'e65ff54ced15'
down_revision: Union[str, Sequence[str], None] = '3607a52cb8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('apps',
    sa.Column('workspace_id', models.types.StringUUID(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('app_code', sa.String(length=64), nullable=False),
    sa.Column('site_key', sa.String(length=64), nullable=False),
    sa.Column('allowed_origins', models.types.JSONColumn(), nullable=False),
    sa.Column('model_provider', sa.String(length=64), nullable=True),
    sa.Column('model_name', sa.String(length=200), nullable=True),
    sa.Column('anonymous_enabled', sa.Boolean(), nullable=False),
    sa.Column('anonymous_role', sa.String(length=64), nullable=True),
    sa.Column('jwt_issuer', sa.String(length=2048), nullable=True),
    sa.Column('jwt_audience', sa.String(length=2048), nullable=True),
    sa.Column('jwks_url', sa.String(length=2048), nullable=True),
    sa.Column('roles_claim', sa.String(length=64), nullable=False),
    sa.Column('id', models.types.StringUUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_apps_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_apps')),
    sa.UniqueConstraint('app_code', name=op.f('uq_apps_app_code')),
    sa.UniqueConstraint('site_key', name=op.f('uq_apps_site_key')),
    sa.UniqueConstraint('workspace_id', 'name', name=op.f('uq_apps_workspace_id_name'))
    )
    op.create_table('app_roles',
    sa.Column('workspace_id', models.types.StringUUID(), nullable=False),
    sa.Column('app_id', models.types.StringUUID(), nullable=False),
    sa.Column('name', sa.String(length=64), nullable=False),
    sa.Column('model_provider', sa.String(length=64), nullable=True),
    sa.Column('model_name', sa.String(length=200), nullable=True),
    sa.Column('draft_prompt', models.types.LongText(), nullable=False),
    sa.Column('published_version', sa.Integer(), nullable=True),
    sa.Column('id', models.types.StringUUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['app_id'], ['apps.id'], name=op.f('fk_app_roles_app_id_apps'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_app_roles_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_app_roles')),
    sa.UniqueConstraint('app_id', 'name', name=op.f('uq_app_roles_app_id_name'))
    )
    op.create_index(op.f('ix_app_roles_app_id'), 'app_roles', ['app_id'], unique=False)
    op.create_table('prompt_versions',
    sa.Column('workspace_id', models.types.StringUUID(), nullable=False),
    sa.Column('role_id', models.types.StringUUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('content', models.types.LongText(), nullable=False),
    sa.Column('published_by', models.types.StringUUID(), nullable=True),
    sa.Column('id', models.types.StringUUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['published_by'], ['accounts.id'], name=op.f('fk_prompt_versions_published_by_accounts'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['role_id'], ['app_roles.id'], name=op.f('fk_prompt_versions_role_id_app_roles'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_prompt_versions_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_prompt_versions')),
    sa.UniqueConstraint('role_id', 'version', name=op.f('uq_prompt_versions_role_id_version'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('prompt_versions')
    op.drop_index(op.f('ix_app_roles_app_id'), table_name='app_roles')
    op.drop_table('app_roles')
    op.drop_table('apps')
