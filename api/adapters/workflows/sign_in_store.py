"""Pending browser sign-ins of credentials and the lock around renewing a token, on Redis (spec W11-03)."""

from collections.abc import Generator
from contextlib import contextmanager, suppress

from pydantic import TypeAdapter
from redis import Redis
from redis.exceptions import LockError

from adapters.redis_keys import HTTP_SIGN_IN_PREFIX, HTTP_TOKEN_LOCK_PREFIX, redis_key
from services.http_credentials.sign_in import PendingHttpSignIn

SIGN_IN = TypeAdapter(PendingHttpSignIn)
SIGN_IN_SECONDS = 600
HOLD_SECONDS, WAIT_SECONDS = 60, 30


class RedisHttpSignInStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def put(self, state: str, sign_in: PendingHttpSignIn) -> None:
        self._redis.set(redis_key(HTTP_SIGN_IN_PREFIX, state), SIGN_IN.dump_json(sign_in), ex=SIGN_IN_SECONDS)

    def take(self, state: str) -> PendingHttpSignIn | None:
        raw = self._redis.getdel(redis_key(HTTP_SIGN_IN_PREFIX, state))
        return SIGN_IN.validate_json(raw) if isinstance(raw, str | bytes) else None


class RedisRenewalLock:
    """The lock expires on its own, so a crashed worker cannot block a credential for long."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    @contextmanager
    def hold(self, credential: str) -> Generator[bool]:
        """False when another holder did not finish in time."""
        name = redis_key(HTTP_TOKEN_LOCK_PREFIX, credential)
        lock = self._redis.lock(name, timeout=HOLD_SECONDS, blocking_timeout=WAIT_SECONDS)
        held = lock.acquire()
        try:
            yield held
        finally:
            if held:
                with suppress(LockError):  # it expired; another holder may have it now
                    lock.release()
