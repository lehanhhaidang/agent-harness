"""`GraphLock` on Redis: one knowledge graph is built at a time in the whole deployment."""

from contextlib import AbstractContextManager

from redis import Redis

from adapters.locks.renewed import LIFETIME_SECONDS, renewed_lock
from adapters.redis_keys import KNOWLEDGE_GRAPH_LOCK


class RedisGraphLock:
    def __init__(self, redis: Redis, lifetime_seconds: float = LIFETIME_SECONDS) -> None:
        self._redis = redis
        self._lifetime = lifetime_seconds

    def hold(self) -> AbstractContextManager[bool]:
        return renewed_lock(self._redis, KNOWLEDGE_GRAPH_LOCK, self._lifetime)
