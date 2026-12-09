"""Pending OAuth sign-ins and the token refresh lock, on Redis (spec P3-03, items 8-10)."""

from collections.abc import Generator
from contextlib import contextmanager, suppress

from pydantic import TypeAdapter
from redis import Redis
from redis.exceptions import LockError

from enums.mcp import McpFailure
from services.mcp.contracts import McpConnectionError, McpServerId, PendingSignIn

SIGN_IN_PREFIX = "mcp:sign-in"
LOCK_PREFIX = "mcp:token"
SIGN_IN = TypeAdapter(PendingSignIn)


class RedisSignInStore:
    def __init__(self, redis: Redis, ttl_seconds: int = 600) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    def put(self, state: str, sign_in: PendingSignIn) -> None:
        self._redis.set(f"{SIGN_IN_PREFIX}:{state}", SIGN_IN.dump_json(sign_in), ex=self._ttl)

    def take(self, state: str) -> PendingSignIn | None:
        raw = self._redis.getdel(f"{SIGN_IN_PREFIX}:{state}")
        return SIGN_IN.validate_json(raw) if isinstance(raw, str | bytes) else None


class RedisTokenLock:
    """The lock expires on its own, so a crashed worker cannot block a server's token for long."""

    def __init__(self, redis: Redis, hold_seconds: int = 60, wait_seconds: int = 30) -> None:
        self._redis = redis
        self._hold = hold_seconds
        self._wait = wait_seconds

    @contextmanager
    def hold(self, server_id: McpServerId) -> Generator[None]:
        lock = self._redis.lock(f"{LOCK_PREFIX}:{server_id}", timeout=self._hold, blocking_timeout=self._wait)
        if not lock.acquire():
            raise McpConnectionError(McpFailure.HANDSHAKE, "Another run is still refreshing the sign-in.")
        try:
            yield
        finally:
            with suppress(LockError):  # it expired; another holder may have it now
                lock.release()
