"""Migrations apply cleanly, match the models, and can be reverted."""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, inspect

from models import TypeBase
from models.base import is_runtime_table
from tests.integration.alembic_support import alembic_config


def _not_runtime(_object: object, name: str | None, type_: str, reflected: bool, _compare_to: object) -> bool:
    return not (type_ == "table" and reflected and is_runtime_table(name))


def test_models_match_migrations(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True, "include_object": _not_runtime})
        diff = compare_metadata(context, TypeBase.metadata)

    assert diff == []


def test_downgrade_to_base_and_upgrade_again(database_url: str, migrated_engine: Engine) -> None:
    config = alembic_config(database_url)

    command.downgrade(config, "base")
    engine = create_engine(database_url)
    try:
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    assert {"workspaces", "accounts", "workspace_members", "setup_state"} <= set(
        inspect(migrated_engine).get_table_names()
    )


def test_deployments_migration_backfills_and_reverts_existing_rows(database_url: str, migrated_engine: Engine) -> None:
    config = alembic_config(database_url)
    command.downgrade(config, "b7e4c2a91d55")
    now = datetime.now(UTC)
    ws_id, app_id, role_id = uuid4(), uuid4(), uuid4()
    user_id, conv_id, msg_id = uuid4(), uuid4(), uuid4()
    long_line = f"  First line {'x' * 150}\nSecond line  "

    with migrated_engine.begin() as conn:
        conn.execute(
            sa.text("INSERT INTO workspaces (id, name, created_at, updated_at) VALUES (:id, 'W', :t, :t)"),
            {"id": ws_id, "t": now},
        )
        conn.execute(
            sa.text(
                "INSERT INTO apps (id, workspace_id, name, app_code, site_key, allowed_origins, "
                "anonymous_enabled, anonymous_role, jwks_url, roles_claim, created_at, updated_at) "
                "VALUES (:id, :ws, 'A', 'OGSNfIENJTcm', 'pk_abc', '[\"http://localhost:8080\"]'::jsonb, "
                "true, 'guest', 'https://host/.well-known/jwks.json', 'roles', :t, :t)"
            ),
            {"id": app_id, "ws": ws_id, "t": now},
        )
        conn.execute(
            sa.text(
                "INSERT INTO app_roles (id, workspace_id, app_id, name, draft_prompt, created_at, updated_at) "
                "VALUES (:id, :ws, :app, 'guest', '', :t, :t)"
            ),
            {"id": role_id, "ws": ws_id, "app": app_id, "t": now},
        )
        conn.execute(
            sa.text(
                "INSERT INTO end_users (id, workspace_id, app_id, subject, is_anonymous, last_seen_at, "
                "created_at, updated_at) VALUES (:id, :ws, :app, 'u-1', false, :t, :t, :t)"
            ),
            {"id": user_id, "ws": ws_id, "app": app_id, "t": now},
        )
        conn.execute(
            sa.text(
                "INSERT INTO conversations (id, workspace_id, app_id, end_user_id, role, created_at, updated_at) "
                "VALUES (:id, :ws, :app, :u, 'guest', :t, :t)"
            ),
            {"id": conv_id, "ws": ws_id, "app": app_id, "u": user_id, "t": now},
        )
        conn.execute(
            sa.text(
                "INSERT INTO messages (id, workspace_id, app_id, conversation_id, end_user_id, role, query, "
                "variables, status, answer, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, "
                "created_at, updated_at) "
                "VALUES (:id, :ws, :app, :c, :u, 'guest', :q, '{}'::jsonb, 'succeeded', 'ok', 0, 0, 0, 0, :t, :t)"
            ),
            {"id": msg_id, "ws": ws_id, "app": app_id, "c": conv_id, "u": user_id, "q": long_line, "t": now},
        )

    try:
        command.upgrade(config, "head")
        with migrated_engine.connect() as conn:
            dep = conn.execute(
                sa.text("SELECT id, kind, code, site_key, anonymous_role_id, enabled, role_match_mode FROM deployments")
            ).one()
            assert (dep.kind, dep.code, dep.site_key, dep.anonymous_role_id, dep.enabled, dep.role_match_mode) == (
                "widget",
                "OGSNfIENJTcm",
                "pk_abc",
                role_id,
                True,
                "direct",
            )
            conv = conn.execute(sa.text("SELECT deployment_id, title FROM conversations")).one()
            assert conv.deployment_id == dep.id
            assert conv.title == f"First line {'x' * 109}"
            assert conn.execute(sa.text("SELECT deployment_id FROM end_users")).scalar_one() == dep.id
            assert conn.execute(sa.text("SELECT deployment_id FROM messages")).scalar_one() == dep.id

        with migrated_engine.begin() as conn:
            conn.execute(
                sa.text("UPDATE deployments SET roles_claim = :claim WHERE id = :id"),
                {"claim": f"https://{'a' * 80}.example/roles", "id": dep.id},
            )
        command.downgrade(config, "a1d9e4f8c201")
        with migrated_engine.connect() as conn:
            truncated_claim = conn.execute(sa.text("SELECT roles_claim FROM deployments")).scalar_one()
            assert len(truncated_claim) == 64

        command.downgrade(config, "b7e4c2a91d55")
        with migrated_engine.connect() as conn:
            restored = conn.execute(
                sa.text("SELECT app_code, site_key, anonymous_enabled, anonymous_role FROM apps")
            ).one()
            assert tuple(restored) == ("OGSNfIENJTcm", "pk_abc", True, "guest")
    finally:
        command.upgrade(config, "head")
        with migrated_engine.begin() as conn:
            conn.execute(sa.text("TRUNCATE workspaces RESTART IDENTITY CASCADE"))
