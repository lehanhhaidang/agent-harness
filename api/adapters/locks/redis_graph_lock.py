"""`GraphLock` on Redis: one knowledge graph is built at a time in the whole deployment.

A build can take long, so the holder renews a short lock while it works. A worker that died frees it within
`LIFETIME_SECONDS`.
"""

import logging
from collections.abc import Generator
from contextlib import contextmanager, suppress
from threading import Event, Thread

from redis import Redis
from redis.exceptions import LockError, RedisError
from redis.lock import Lock

from adapters.redis_keys import KNOWLEDGE_GRAPH_LOCK

logger = logging.getLogger(__name__)

LIFETIME_SECONDS = 120.0


class RedisGraphLock:
    def __init__(self, redis: Redis, lifetime_seconds: float = LIFETIME_SECONDS) -> None:
        self._redis = redis
        self._lifetime = lifetime_seconds

    @contextmanager
    def hold(self) -> Generator[bool]:
        # Renewed from another thread, so the token cannot be thread-local.
        lock = self._redis.lock(KNOWLEDGE_GRAPH_LOCK, timeout=self._lifetime, blocking=False, thread_local=False)
        if not lock.acquire(blocking=False):
            yield False
            return
        done = Event()
        renewer = Thread(target=self._renew, args=(lock, done), name="knowledge-graph-lock", daemon=True)
        renewer.start()
        try:
            yield True
        finally:
            done.set()
            renewer.join()
            with suppress(LockError):
                lock.release()

    def _renew(self, lock: Lock, done: Event) -> None:
        while not done.wait(self._lifetime / 4):
            try:
                lock.reacquire()
            except LockError:
                logger.exception("lost the knowledge graph lock while building")
                return
            except RedisError as error:
                logger.warning("could not renew the knowledge graph lock: %s", error)
