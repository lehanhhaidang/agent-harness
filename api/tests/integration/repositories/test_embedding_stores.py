"""Document embedding cache and usage ledger on PostgreSQL; query cache on Redis."""

import math
from uuid import UUID

from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from adapters.embeddings.redis_query_cache import RedisQueryEmbeddingCache
from enums.providers import EmbeddingPurpose
from libs.caller import WorkspaceId
from models import EmbeddingUsage, Workspace
from repositories.embeddings.embedding_repository import SqlDocumentEmbeddingCache, SqlEmbeddingUsageLedger
from services.embeddings.contracts import UsageEntry
from services.embeddings.service import normalized


def workspace(session_factory: sessionmaker[Session], name: str) -> WorkspaceId:
    with session_factory.begin() as session:
        ws = Workspace(name=name)
        session.add(ws)
        session.flush()
        return WorkspaceId(ws.id)


def close(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return len(a) == len(b) and all(math.isclose(x, y, rel_tol=1e-6) for x, y in zip(a, b, strict=True))


def test_document_cache_is_scoped_and_idempotent(session_factory: sessionmaker[Session]) -> None:
    cache = SqlDocumentEmbeddingCache(session_factory)
    ws_a, ws_b = workspace(session_factory, "A"), workspace(session_factory, "B")
    vector = normalized([1.0, 2.0, 2.0])

    cache.put_many(ws_a, "openai", "small", {"h1": vector})
    cache.put_many(ws_a, "openai", "small", {"h1": normalized([9.0, 0.0, 0.0]), "h2": vector})

    found = cache.get_many(ws_a, "openai", "small", ["h1", "h2", "h3"])
    assert set(found) == {"h1", "h2"}
    assert close(found["h1"], vector)
    assert cache.get_many(ws_b, "openai", "small", ["h1"]) == {}
    assert cache.get_many(ws_a, "openai", "large", ["h1"]) == {}


def test_usage_ledger_keeps_one_row_per_call(session_factory: sessionmaker[Session]) -> None:
    ledger = SqlEmbeddingUsageLedger(session_factory)
    ws = workspace(session_factory, "A")

    ledger.record(ws, UsageEntry(provider="openai", model="small", purpose=EmbeddingPurpose.DOCUMENT, input_tokens=120))
    ledger.record(ws, UsageEntry(provider="openai", model="small", purpose=EmbeddingPurpose.QUERY, input_tokens=5))

    with session_factory() as session:
        rows = session.scalars(select(EmbeddingUsage).order_by(EmbeddingUsage.input_tokens)).all()
        assert [(r.workspace_id, r.purpose, r.input_tokens) for r in rows] == [
            (ws, EmbeddingPurpose.QUERY, 5),
            (ws, EmbeddingPurpose.DOCUMENT, 120),
        ]


def test_query_cache_has_a_sliding_expiry(redis_client: Redis) -> None:
    cache = RedisQueryEmbeddingCache(redis_client, ttl_seconds=600)
    ws_a, ws_b = WorkspaceId(UUID(int=1)), WorkspaceId(UUID(int=2))
    vector = normalized([3.0, 4.0])

    cache.put(ws_a, "openai", "small", "q", vector)
    key = f"embedding:query:{ws_a}:openai:small:q"
    redis_client.expire(key, 5)

    found = cache.get(ws_a, "openai", "small", "q")
    assert found is not None
    assert close(found, vector)
    assert redis_client.ttl(key) > 5
    assert cache.get(ws_b, "openai", "small", "q") is None
