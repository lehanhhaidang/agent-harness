"""Redis client, built once by the composition root."""

from redis import Redis


def build_redis(url: str) -> Redis:
    """Client that returns `str` values. Commands raise on connection errors; callers do not retry silently."""
    return Redis.from_url(url, decode_responses=True, health_check_interval=30)
