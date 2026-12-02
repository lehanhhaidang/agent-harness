"""Migrations apply cleanly, match the models, and can be reverted."""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, inspect

from models import TypeBase
from tests.integration.alembic_support import alembic_config


def test_models_match_migrations(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), TypeBase.metadata)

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
