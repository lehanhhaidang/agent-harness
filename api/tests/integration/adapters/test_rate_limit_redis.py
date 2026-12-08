"""The Redis sliding-window limiter against a real Redis (spec P2-05 examples 3, 7, 9, 11)."""

from uuid import uuid4

from redis import Redis

from adapters.rate_limits.redis_sliding_window import RedisSlidingWindowLimiter
from libs.rate_limits import RateRule


def keys() -> tuple[str, str]:
    workspace = uuid4()
    return f"ratelimit:{workspace}:end_user:{uuid4()}", f"ratelimit:{workspace}:deployment:{uuid4()}"


def test_allows_up_to_the_limit_then_refuses_with_retry_after(redis_client: Redis) -> None:
    limiter = RedisSlidingWindowLimiter(redis_client)
    key, _ = keys()
    rule = RateRule(key, limit=2, window_seconds=60)

    assert [limiter.hit([rule]).allowed for _ in range(2)] == [True, True]
    refused = limiter.hit([rule])

    assert not refused.allowed
    assert 59 <= refused.retry_after_seconds <= 60
    assert redis_client.zcard(key) == 2
    assert 0 < redis_client.pttl(key) <= 60_000


def test_a_refused_request_is_recorded_in_no_key(redis_client: Redis) -> None:
    limiter = RedisSlidingWindowLimiter(redis_client)
    user_key, deployment_key = keys()
    user = RateRule(user_key, limit=5, window_seconds=60)
    deployment = RateRule(deployment_key, limit=1, window_seconds=60)

    assert limiter.hit([user, deployment]).allowed
    assert not limiter.hit([user, deployment]).allowed

    assert (redis_client.zcard(user_key), redis_client.zcard(deployment_key)) == (1, 1)


def test_entries_leave_the_window(redis_client: Redis) -> None:
    limiter = RedisSlidingWindowLimiter(redis_client)
    key, _ = keys()
    rule = RateRule(key, limit=1, window_seconds=1)
    redis_client.zadd(key, {"old": 0})  # far outside any window

    assert limiter.hit([rule]).allowed
    assert redis_client.zscore(key, "old") is None


def test_redis_down_allows_the_request() -> None:
    unreachable = Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2, decode_responses=True)
    limiter = RedisSlidingWindowLimiter(unreachable)

    assert limiter.hit([RateRule("ratelimit:w:end_user:u", limit=1, window_seconds=60)]).allowed
