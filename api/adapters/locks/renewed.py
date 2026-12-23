"""A Redis lock for work that can take long: the holder renews a short lock while it works, so a worker that died
frees it within the lifetime."""

import logging
from collections.abc import Generator
from contextlib import contextmanager, suppress
from threading import Event, Thread

from redis import Redis
from redis.exceptions import LockError, RedisError
from redis.lock import Lock

logger = logging.getLogger(__name__)

LIFETIME_SECONDS = 120.0


@contextmanager
def renewed_lock(redis: Redis, key: str, lifetime_seconds: float = LIFETIME_SECONDS) -> Generator[bool]:
    """Yields whether the lock is held; never waits for it."""
    # Renewed from another thread, so the token cannot be thread-local.
    lock = redis.lock(key, timeout=lifetime_seconds, blocking=False, thread_local=False)
    if not lock.acquire(blocking=False):
        yield False
        return
    done = Event()
    renewer = Thread(target=_renew, args=(lock, key, lifetime_seconds, done), name=f"lock {key}", daemon=True)
    renewer.start()
    try:
        yield True
    finally:
        done.set()
        renewer.join()
        with suppress(LockError):
            lock.release()


def _renew(lock: Lock, key: str, lifetime: float, done: Event) -> None:
    while not done.wait(lifetime / 4):
        try:
            lock.reacquire()
        except LockError:
            logger.exception("lost the lock %s while working", key)
            return
        except RedisError as error:
            logger.warning("could not renew the lock %s: %s", key, error)
