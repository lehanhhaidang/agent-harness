"""add deployments and message attachments

Revision ID: a1d9e4f8c201
Revises: b7e4c2a91d55
Create Date: 2026-12-06 16:30:00.000000

"""

import secrets
from collections.abc import Sequence
from uuid import UUID

import sqlalchemy as sa
from alembic import op

import models.types
from domain.ingestion.text import normalize_text
from libs.ids import new_id

# revision identifiers, used by Alembic.
revision: str = "a1d9e4f8c201"
down_revision: str | Sequence[str] | None = "b7e4c2a91d55"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAX_TITLE_CHARS = 120

_APPS = sa.table(
    "apps",
    sa.column("id", models.types.StringUUID()),
    sa.column("workspace_id", models.types.StringUUID()),
    sa.column("app_code", sa.String(64)),
    sa.column("site_key", sa.String(64)),
    sa.column("allowed_origins", models.types.JSONColumn()),
    sa.column("anonymous_enabled", sa.Boolean()),
    sa.column("anonymous_role", sa.String(64)),
    sa.column("jwt_issuer", sa.String(2048)),
    sa.column("jwt_audience", sa.String(2048)),
    sa.column("jwks_url", sa.String(2048)),
    sa.column("roles_claim", sa.String(64)),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_ROLES = sa.table(
    "app_roles",
    sa.column("id", models.types.StringUUID()),
    sa.column("app_id", models.types.StringUUID()),
    sa.column("name", sa.String(64)),
)

_DEPLOYMENTS = sa.table(
    "deployments",
    sa.column("id", models.types.StringUUID()),
    sa.column("workspace_id", models.types.StringUUID()),
    sa.column("app_id", models.types.StringUUID()),
    sa.column("kind", sa.String(32)),
    sa.column("name", sa.String(255)),
    sa.column("code", sa.String(64)),
    sa.column("enabled", sa.Boolean()),
    sa.column("site_key", sa.String(64)),
    sa.column("allowed_origins", models.types.JSONColumn()),
    sa.column("anonymous_enabled", sa.Boolean()),
    sa.column("anonymous_role_id", models.types.StringUUID()),
    sa.column("jwt_issuer", sa.String(2048)),
    sa.column("jwt_audience", sa.String(2048)),
    sa.column("jwks_url", sa.String(2048)),
    sa.column("roles_claim", sa.String(64)),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_END_USERS = sa.table(
    "end_users",
    sa.column("id", models.types.StringUUID()),
    sa.column("app_id", models.types.StringUUID()),
    sa.column("deployment_id", models.types.StringUUID()),
    sa.column("subject", sa.String(255)),
    sa.column("created_at", sa.DateTime(timezone=True)),
)

_CONVERSATIONS = sa.table(
    "conversations",
    sa.column("id", models.types.StringUUID()),
    sa.column("app_id", models.types.StringUUID()),
    sa.column("deployment_id", models.types.StringUUID()),
    sa.column("end_user_id", models.types.StringUUID()),
    sa.column("title", sa.String(255)),
)

_MESSAGES = sa.table(
    "messages",
    sa.column("id", models.types.StringUUID()),
    sa.column("app_id", models.types.StringUUID()),
    sa.column("deployment_id", models.types.StringUUID()),
    sa.column("conversation_id", models.types.StringUUID()),
    sa.column("end_user_id", models.types.StringUUID()),
    sa.column("query", models.types.LongText()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)


def _title_from_query(query: str) -> str | None:
    normalized = normalize_text(query)
    first_line = next((line for line in normalized.split("\n") if line), "")
    return first_line[:MAX_TITLE_CHARS] or None


def _backfill_deployments(conn: sa.Connection) -> None:
    role_rows = conn.execute(sa.select(_ROLES.c.app_id, _ROLES.c.name, _ROLES.c.id)).all()
    role_ids: dict[tuple[UUID, str], UUID] = {(row.app_id, row.name): row.id for row in role_rows}

    for app in conn.execute(sa.select(_APPS)).all():
        role_id = role_ids.get((app.id, app.anonymous_role)) if app.anonymous_role else None
        dep_id = new_id()
        conn.execute(
            sa.insert(_DEPLOYMENTS).values(
                id=dep_id,
                workspace_id=app.workspace_id,
                app_id=app.id,
                kind="widget",
                name="Web widget",
                code=app.app_code,
                enabled=True,
                site_key=app.site_key,
                allowed_origins=app.allowed_origins,
                anonymous_enabled=bool(app.anonymous_enabled and role_id is not None),
                anonymous_role_id=role_id,
                jwt_issuer=app.jwt_issuer,
                jwt_audience=app.jwt_audience,
                jwks_url=app.jwks_url,
                roles_claim=app.roles_claim,
                created_at=app.created_at,
                updated_at=app.updated_at,
            )
        )
        conn.execute(sa.update(_END_USERS).where(_END_USERS.c.app_id == app.id).values(deployment_id=dep_id))
        conn.execute(sa.update(_CONVERSATIONS).where(_CONVERSATIONS.c.app_id == app.id).values(deployment_id=dep_id))
        conn.execute(sa.update(_MESSAGES).where(_MESSAGES.c.app_id == app.id).values(deployment_id=dep_id))

    seen_conversations: set[UUID] = set()
    ordered_messages = sa.select(_MESSAGES.c.conversation_id, _MESSAGES.c.query).order_by(
        _MESSAGES.c.created_at, _MESSAGES.c.id
    )
    for row in conn.execute(ordered_messages).all():
        if row.conversation_id in seen_conversations:
            continue
        seen_conversations.add(row.conversation_id)
        title = _title_from_query(row.query)
        if title is not None:
            conn.execute(
                sa.update(_CONVERSATIONS).where(_CONVERSATIONS.c.id == row.conversation_id).values(title=title)
            )


def _restore_app_columns(conn: sa.Connection) -> None:
    role_rows = conn.execute(sa.select(_ROLES.c.id, _ROLES.c.name)).all()
    role_names: dict[UUID, str] = {row.id: row.name for row in role_rows}
    deployments_by_app: dict[UUID, sa.Row[tuple]] = {}
    ordered_deps = (
        sa.select(_DEPLOYMENTS).where(_DEPLOYMENTS.c.kind == "widget").order_by(_DEPLOYMENTS.c.created_at)
    )
    for dep in conn.execute(ordered_deps).all():
        deployments_by_app.setdefault(dep.app_id, dep)

    for app in conn.execute(sa.select(_APPS.c.id)).all():
        dep = deployments_by_app.get(app.id)
        if dep is not None:
            role_name = role_names.get(dep.anonymous_role_id) if dep.anonymous_role_id else None
            values = {
                "app_code": dep.code,
                "site_key": dep.site_key or f"pk_{secrets.token_urlsafe(24)}",
                "allowed_origins": dep.allowed_origins,
                "anonymous_enabled": dep.anonymous_enabled,
                "anonymous_role": role_name,
                "jwt_issuer": dep.jwt_issuer,
                "jwt_audience": dep.jwt_audience,
                "jwks_url": dep.jwks_url,
                "roles_claim": dep.roles_claim,
            }
        else:
            values = {
                "app_code": secrets.token_urlsafe(9),
                "site_key": f"pk_{secrets.token_urlsafe(24)}",
                "allowed_origins": [],
                "anonymous_enabled": False,
                "anonymous_role": None,
                "jwt_issuer": None,
                "jwt_audience": None,
                "jwks_url": None,
                "roles_claim": "roles",
            }
        conn.execute(sa.update(_APPS).where(_APPS.c.id == app.id).values(**values))

    # Merge cross-deployment duplicates of (app_id, subject) before restoring the app-scoped unique constraint.
    canonical: dict[tuple[UUID, str], UUID] = {}
    for user in conn.execute(sa.select(_END_USERS).order_by(_END_USERS.c.created_at, _END_USERS.c.id)).all():
        key = (user.app_id, user.subject)
        keeper = canonical.get(key)
        if keeper is None:
            canonical[key] = user.id
            continue
        conn.execute(sa.update(_CONVERSATIONS).where(_CONVERSATIONS.c.end_user_id == user.id).values(end_user_id=keeper))
        conn.execute(sa.update(_MESSAGES).where(_MESSAGES.c.end_user_id == user.id).values(end_user_id=keeper))
        conn.execute(sa.delete(_END_USERS).where(_END_USERS.c.id == user.id))


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "deployments",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("site_key", sa.String(length=64), nullable=True),
        sa.Column("allowed_origins", models.types.JSONColumn(), nullable=False),
        sa.Column("anonymous_enabled", sa.Boolean(), nullable=False),
        sa.Column("anonymous_role_id", models.types.StringUUID(), nullable=True),
        sa.Column("jwt_issuer", sa.String(length=2048), nullable=True),
        sa.Column("jwt_audience", sa.String(length=2048), nullable=True),
        sa.Column("jwks_url", sa.String(length=2048), nullable=True),
        sa.Column("roles_claim", sa.String(length=64), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["anonymous_role_id"],
            ["app_roles.id"],
            name=op.f("fk_deployments_anonymous_role_id_app_roles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["app_id"],
            ["apps.id"],
            name=op.f("fk_deployments_app_id_apps"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_deployments_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployments")),
        sa.UniqueConstraint("code", name=op.f("uq_deployments_code")),
        sa.UniqueConstraint("site_key", name=op.f("uq_deployments_site_key")),
    )
    op.create_index("ix_deployments_workspace_app", "deployments", ["workspace_id", "app_id"], unique=False)
    op.create_index(op.f("ix_deployments_anonymous_role_id"), "deployments", ["anonymous_role_id"], unique=False)

    op.add_column("end_users", sa.Column("deployment_id", models.types.StringUUID(), nullable=True))
    op.add_column("end_users", sa.Column("account_id", models.types.StringUUID(), nullable=True))
    op.add_column("conversations", sa.Column("deployment_id", models.types.StringUUID(), nullable=True))
    op.add_column("conversations", sa.Column("title", sa.String(length=255), nullable=True))
    op.add_column("messages", sa.Column("deployment_id", models.types.StringUUID(), nullable=True))

    _backfill_deployments(op.get_bind())

    op.alter_column("end_users", "deployment_id", existing_type=models.types.StringUUID(), nullable=False)
    op.drop_constraint(op.f("uq_end_users_app_id_subject"), "end_users", type_="unique")
    op.create_unique_constraint(
        op.f("uq_end_users_workspace_id_deployment_id_subject"),
        "end_users",
        ["workspace_id", "deployment_id", "subject"],
    )
    op.create_index(op.f("ix_end_users_account_id"), "end_users", ["account_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_end_users_deployment_id_deployments"),
        "end_users",
        "deployments",
        ["deployment_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_end_users_account_id_accounts"),
        "end_users",
        "accounts",
        ["account_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.alter_column("conversations", "deployment_id", existing_type=models.types.StringUUID(), nullable=False)
    op.create_index(
        "ix_conversations_workspace_deployment_user",
        "conversations",
        ["workspace_id", "deployment_id", "end_user_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_conversations_deployment_id_deployments"),
        "conversations",
        "deployments",
        ["deployment_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.alter_column("messages", "deployment_id", existing_type=models.types.StringUUID(), nullable=False)
    op.create_foreign_key(
        op.f("fk_messages_deployment_id_deployments"),
        "messages",
        "deployments",
        ["deployment_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_table(
        "message_attachments",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("app_id", models.types.StringUUID(), nullable=False),
        sa.Column("message_id", models.types.StringUUID(), nullable=False),
        sa.Column("file_id", models.types.StringUUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_id"],
            ["apps.id"],
            name=op.f("fk_message_attachments_app_id_apps"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["files.id"],
            name=op.f("fk_message_attachments_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_message_attachments_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_message_attachments_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_attachments")),
        sa.UniqueConstraint("message_id", "position", name=op.f("uq_message_attachments_message_id_position")),
    )
    op.create_index(
        "ix_message_attachments_workspace_message",
        "message_attachments",
        ["workspace_id", "message_id"],
        unique=False,
    )
    op.create_index(op.f("ix_message_attachments_file_id"), "message_attachments", ["file_id"], unique=False)

    op.drop_constraint(op.f("uq_apps_site_key"), "apps", type_="unique")
    op.drop_constraint(op.f("uq_apps_app_code"), "apps", type_="unique")
    op.drop_column("apps", "roles_claim")
    op.drop_column("apps", "jwks_url")
    op.drop_column("apps", "jwt_audience")
    op.drop_column("apps", "jwt_issuer")
    op.drop_column("apps", "anonymous_role")
    op.drop_column("apps", "anonymous_enabled")
    op.drop_column("apps", "allowed_origins")
    op.drop_column("apps", "site_key")
    op.drop_column("apps", "app_code")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column("apps", sa.Column("app_code", sa.String(length=64), nullable=True))
    op.add_column("apps", sa.Column("site_key", sa.String(length=64), nullable=True))
    op.add_column("apps", sa.Column("allowed_origins", models.types.JSONColumn(), nullable=True))
    op.add_column("apps", sa.Column("anonymous_enabled", sa.Boolean(), nullable=True))
    op.add_column("apps", sa.Column("anonymous_role", sa.String(length=64), nullable=True))
    op.add_column("apps", sa.Column("jwt_issuer", sa.String(length=2048), nullable=True))
    op.add_column("apps", sa.Column("jwt_audience", sa.String(length=2048), nullable=True))
    op.add_column("apps", sa.Column("jwks_url", sa.String(length=2048), nullable=True))
    op.add_column("apps", sa.Column("roles_claim", sa.String(length=64), nullable=True))

    _restore_app_columns(op.get_bind())

    op.alter_column("apps", "app_code", existing_type=sa.String(length=64), nullable=False)
    op.alter_column("apps", "site_key", existing_type=sa.String(length=64), nullable=False)
    op.alter_column("apps", "allowed_origins", existing_type=models.types.JSONColumn(), nullable=False)
    op.alter_column("apps", "anonymous_enabled", existing_type=sa.Boolean(), nullable=False)
    op.alter_column("apps", "roles_claim", existing_type=sa.String(length=64), nullable=False)
    op.create_unique_constraint(op.f("uq_apps_app_code"), "apps", ["app_code"])
    op.create_unique_constraint(op.f("uq_apps_site_key"), "apps", ["site_key"])

    op.drop_index(op.f("ix_message_attachments_file_id"), table_name="message_attachments")
    op.drop_index("ix_message_attachments_workspace_message", table_name="message_attachments")
    op.drop_table("message_attachments")

    op.drop_constraint(op.f("fk_messages_deployment_id_deployments"), "messages", type_="foreignkey")
    op.drop_column("messages", "deployment_id")

    op.drop_constraint(op.f("fk_conversations_deployment_id_deployments"), "conversations", type_="foreignkey")
    op.drop_index("ix_conversations_workspace_deployment_user", table_name="conversations")
    op.drop_column("conversations", "title")
    op.drop_column("conversations", "deployment_id")

    op.drop_constraint(op.f("fk_end_users_account_id_accounts"), "end_users", type_="foreignkey")
    op.drop_constraint(op.f("fk_end_users_deployment_id_deployments"), "end_users", type_="foreignkey")
    op.drop_index(op.f("ix_end_users_account_id"), table_name="end_users")
    op.drop_constraint(op.f("uq_end_users_workspace_id_deployment_id_subject"), "end_users", type_="unique")
    op.create_unique_constraint(op.f("uq_end_users_app_id_subject"), "end_users", ["app_id", "subject"])
    op.drop_column("end_users", "account_id")
    op.drop_column("end_users", "deployment_id")

    op.drop_index(op.f("ix_deployments_anonymous_role_id"), table_name="deployments")
    op.drop_index("ix_deployments_workspace_app", table_name="deployments")
    op.drop_table("deployments")
