"""Refresh tokens and the sign-in limiter against a real Redis."""

from uuid import uuid4

from redis import Redis

from adapters.auth.redis_stores import RedisLoginLimiter, RedisRefreshTokenStore
from libs.caller import AccountId, WorkspaceId
from services.accounts.contracts import AccessClaims


def test_refresh_token_is_single_use_and_not_stored_in_clear(redis_client: Redis) -> None:
    store = RedisRefreshTokenStore(redis_client, ttl_seconds=60)
    claims = AccessClaims(account_id=AccountId(uuid4()), workspace_id=WorkspaceId(uuid4()))

    token = store.create(claims)

    assert not any(token in key for key in redis_client.scan_iter("*"))
    assert store.consume(token) == claims
    assert store.consume(token) is None


def test_revoked_refresh_token_cannot_be_used(redis_client: Redis) -> None:
    store = RedisRefreshTokenStore(redis_client, ttl_seconds=60)
    token = store.create(AccessClaims(account_id=AccountId(uuid4()), workspace_id=WorkspaceId(uuid4())))

    store.revoke(token)

    assert store.consume(token) is None


def test_limiter_locks_after_max_failures_and_resets(redis_client: Redis) -> None:
    limiter = RedisLoginLimiter(redis_client, max_failures=2, lockout_seconds=60)

    limiter.record_failure("a@example.com")
    assert not limiter.is_locked("a@example.com")
    limiter.record_failure("a@example.com")
    assert limiter.is_locked("a@example.com")
    assert redis_client.ttl(next(iter(redis_client.scan_iter("auth:login_failures:*")))) > 0

    limiter.reset("a@example.com")
    assert not limiter.is_locked("a@example.com")
