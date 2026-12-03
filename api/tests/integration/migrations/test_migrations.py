"""Migrations apply cleanly, match the models, and can be reverted."""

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
