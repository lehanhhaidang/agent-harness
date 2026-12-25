"""Integration fixtures: one real PostgreSQL and one real Redis per test session.

Tables are truncated and Redis is flushed after each test that uses them. Needs
Docker. Every test in this tree is marked `integration`.
"""

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse

import pytest
from alembic import command
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis import Redis
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app import create_app
from configs import HarnessSettings
from models import TypeBase
from tests.conftest import TEST_SECRET_KEY
from tests.integration.alembic_support import alembic_config

POSTGRES_IMAGE = "pgvector/pgvector:pg17"
REDIS_IMAGE = "redis:8-alpine"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/integration" in item.path.as_posix():
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with PostgresContainer(POSTGRES_IMAGE, driver="psycopg") as postgres:
        yield postgres.get_connection_url()


@pytest.fixture(scope="session")
def migrated_engine(database_url: str) -> Iterator[Engine]:
    command.upgrade(alembic_config(database_url), "head")
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(migrated_engine: Engine) -> Iterator[sessionmaker[Session]]:
    yield sessionmaker(bind=migrated_engine, expire_on_commit=False)
    table_names = ", ".join(f'"{table.name}"' for table in reversed(TypeBase.metadata.sorted_tables))
    with migrated_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))


@pytest.fixture(scope="session")
def redis_container() -> Iterator[RedisContainer]:
    with RedisContainer(REDIS_IMAGE) as container:
        yield container


@pytest.fixture
def redis_client(redis_container: RedisContainer) -> Iterator[Redis]:
    client = Redis(
        host=redis_container.get_container_host_ip(),
        port=int(redis_container.get_exposed_port(6379)),
        decode_responses=True,
    )
    yield client
    client.flushdb()
    client.close()


@pytest.fixture
def integration_settings(
    database_url: str, redis_client: Redis, session_factory: sessionmaker[Session], tmp_path: Path
) -> HarnessSettings:
    """Settings pointing at the test containers. Depends on the cleaning fixtures so each test starts empty.

    Files go to the test's own directory: every new workspace stores a copy of the guide, which would otherwise pile
    up in `storage/files`."""
    db = urlparse(database_url)
    redis_kwargs = redis_client.connection_pool.connection_kwargs
    return HarnessSettings(
        HARNESS_SECRET_KEY=SecretStr(TEST_SECRET_KEY),
        DB_HOST=db.hostname or "localhost",
        DB_PORT=db.port or 5432,
        DB_USERNAME=db.username or "",
        DB_PASSWORD=SecretStr(db.password or ""),
        DB_DATABASE=db.path.lstrip("/"),
        REDIS_HOST=redis_kwargs["host"],
        REDIS_PORT=int(redis_kwargs["port"]),
        STORAGE_FILES_ROOT=str(tmp_path / "files"),
        _env_file=None,
    )


@pytest.fixture
def client(integration_settings: HarnessSettings) -> Iterator[TestClient]:
    with TestClient(create_app(integration_settings)) as test_client:
        yield test_client
