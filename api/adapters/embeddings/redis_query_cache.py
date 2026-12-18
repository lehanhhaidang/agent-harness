"""`QueryEmbeddingCache` on Redis: one key per (workspace, provider, model, text hash), sliding expiry."""

from redis import Redis

from adapters.redis_keys import EMBEDDING_QUERY_PREFIX, redis_key
from libs.caller import WorkspaceId
from libs.vectors import pack_vector, unpack_vector
from services.embeddings.contracts import Vector


class RedisQueryEmbeddingCache:
    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        """`redis` may decode responses; vectors are stored as hex text so either client mode works."""
        self._redis = redis
        self._ttl = ttl_seconds

    def get(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str) -> Vector | None:
        key = _key(workspace_id, provider, model, text_hash)
        value = self._redis.get(key)
        if value is None:
            return None
        self._redis.expire(key, self._ttl)
        text = value.decode() if isinstance(value, bytes) else value
        return unpack_vector(bytes.fromhex(text))

    def put(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str, vector: Vector) -> None:
        self._redis.set(_key(workspace_id, provider, model, text_hash), pack_vector(vector).hex(), ex=self._ttl)


def _key(workspace_id: WorkspaceId, provider: str, model: str, text_hash: str) -> str:
    return redis_key(EMBEDDING_QUERY_PREFIX, workspace_id, provider, model, text_hash)
