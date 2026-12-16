"""`RunLock` on Redis: one worker at a time continues a paused run (spec P3-07).

The lock expires on its own (`timeout`), so a worker that died blocks its run only for that long; the timeout must
exceed the longest run.
"""

from collections.abc import Generator
from contextlib import contextmanager, suppress
from uuid import UUID

from redis import Redis
from redis.exceptions import LockError

KEY_PREFIX = "chat:resume"


class RedisRunLock:
    def __init__(self, redis: Redis, timeout_seconds: int, key_prefix: str = KEY_PREFIX) -> None:
        self._redis = redis
        self._timeout = timeout_seconds
        self._prefix = key_prefix

    @contextmanager
    def hold(self, run_id: UUID) -> Generator[bool]:
        lock = self._redis.lock(f"{self._prefix}:{run_id}", timeout=self._timeout, blocking=False)
        held = bool(lock.acquire(blocking=False))
        try:
            yield held
        finally:
            if held:
                with suppress(LockError):  # it expired; another worker may have it now
                    lock.release()
