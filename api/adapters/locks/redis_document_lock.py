"""`DocumentLock` on Redis: one indexer per document across every worker process.

The lock expires on its own (`timeout`) so a crashed worker cannot block a document forever;
the timeout must exceed the longest indexing run.
"""

from redis import Redis
from redis.exceptions import LockError
from redis.lock import Lock

from adapters.redis_keys import INGESTION_DOCUMENT_LOCK_PREFIX, redis_key
from services.knowledge.contracts import DocumentId


class RedisLockHandle:
    def __init__(self, lock: Lock) -> None:
        self._lock = lock

    def release(self) -> None:
        """Release if still held; a lock that already expired is not an error."""
        try:
            self._lock.release()
        except LockError:
            return


class RedisDocumentLock:
    def __init__(self, redis: Redis, timeout_seconds: int) -> None:
        self._redis = redis
        self._timeout = timeout_seconds

    def acquire(self, doc_id: DocumentId) -> RedisLockHandle | None:
        lock = self._redis.lock(
            redis_key(INGESTION_DOCUMENT_LOCK_PREFIX, doc_id), timeout=self._timeout, blocking=False
        )
        return RedisLockHandle(lock) if lock.acquire(blocking=False) else None

    def break_lock(self, doc_id: DocumentId) -> None:
        self._redis.delete(redis_key(INGESTION_DOCUMENT_LOCK_PREFIX, doc_id))
