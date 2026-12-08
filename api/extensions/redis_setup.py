"""Redis client, built once by the composition root."""

from redis import Redis
from redis.asyncio import Redis as AsyncRedis


def build_redis(url: str) -> Redis:
    """Client that returns `str` values. Commands raise on connection errors; callers do not retry silently."""
    return Redis.from_url(url, decode_responses=True, health_check_interval=30)


def build_async_redis(url: str) -> AsyncRedis:
    """Asyncio client for waits that must not hold a thread (event streams). Connects on first use."""
    return AsyncRedis.from_url(url, decode_responses=True, health_check_interval=30)
