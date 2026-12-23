"""Redis-backed refresh tokens and sign-in limiter.

Keys hold SHA-256 digests, never raw tokens or emails, so a Redis dump does not
leak usable tokens or the list of admin emails.
"""

import hashlib
import json
import secrets
from uuid import UUID

from redis import Redis

from adapters.redis_keys import AUTH_LOGIN_FAILURES_PREFIX, AUTH_REFRESH_PREFIX, redis_key
from libs.caller import AccountId, WorkspaceId
from services.accounts.contracts import AccessClaims


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class RedisRefreshTokenStore:
    """Opaque refresh tokens. `consume` uses GETDEL, so a token can be used once even under concurrency."""

    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    def create(self, claims: AccessClaims) -> str:
        token = secrets.token_urlsafe(32)
        value = json.dumps(
            {
                "account_id": str(claims.account_id),
                "workspace_id": str(claims.workspace_id),
                "session_version": claims.session_version,
            }
        )
        self._redis.set(redis_key(AUTH_REFRESH_PREFIX, _digest(token)), value, ex=self._ttl)
        return token

    def consume(self, token: str) -> AccessClaims | None:
        raw = self._redis.getdel(redis_key(AUTH_REFRESH_PREFIX, _digest(token)))
        if not isinstance(raw, str):
            return None
        data = json.loads(raw)
        return AccessClaims(
            account_id=AccountId(UUID(data["account_id"])),
            workspace_id=WorkspaceId(UUID(data["workspace_id"])),
            session_version=data.get("session_version", 0),
        )

    def revoke(self, token: str) -> None:
        self._redis.delete(redis_key(AUTH_REFRESH_PREFIX, _digest(token)))


class RedisLoginLimiter:
    """Counts failed sign-ins per email; the counter expires `lockout_seconds` after the first failure."""

    def __init__(self, redis: Redis, max_failures: int, lockout_seconds: int) -> None:
        self._redis = redis
        self._max = max_failures
        self._window = lockout_seconds

    def is_locked(self, email: str) -> bool:
        count = self._redis.get(redis_key(AUTH_LOGIN_FAILURES_PREFIX, _digest(email)))
        return isinstance(count, str) and int(count) >= self._max

    def record_failure(self, email: str) -> None:
        key = redis_key(AUTH_LOGIN_FAILURES_PREFIX, _digest(email))
        pipeline = self._redis.pipeline()
        pipeline.incr(key)
        pipeline.expire(key, self._window, nx=True)
        pipeline.execute()

    def reset(self, email: str) -> None:
        self._redis.delete(redis_key(AUTH_LOGIN_FAILURES_PREFIX, _digest(email)))
