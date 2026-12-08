"""Sliding-window rate limiter on Redis sorted sets, checked and recorded in one Lua script.

Each key is a sorted set of request ids scored by their time in milliseconds. The script reads the time from
`redis.call('TIME')`, so API replicas with skewed clocks agree, drops entries older than each key's window,
and records the request in every key only when every key has room. A refused request adds nothing and does
not extend any key's expiry. When Redis does not answer, the request is allowed and a warning is logged:
rate limits protect capacity, and refusing every chat while Redis is down would be worse.
"""

import logging
import uuid
from collections.abc import Sequence

from redis import Redis
from redis.exceptions import RedisError

from libs.rate_limits import RateDecision, RateRule, retry_after_seconds

logger = logging.getLogger(__name__)

_SCRIPT = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local wait = 0
for i, key in ipairs(KEYS) do
  local limit = tonumber(ARGV[2 * i])
  local window = tonumber(ARGV[2 * i + 1])
  redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
  if redis.call('ZCARD', key) >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local until_free = tonumber(oldest[2]) + window - now
    if until_free < 1 then until_free = 1 end
    if until_free > wait then wait = until_free end
  end
end
if wait > 0 then return wait end
for i, key in ipairs(KEYS) do
  redis.call('ZADD', key, now, ARGV[1])
  redis.call('PEXPIRE', key, tonumber(ARGV[2 * i + 1]))
end
return 0
"""


class RedisSlidingWindowLimiter:
    def __init__(self, redis: Redis) -> None:
        self._script = redis.register_script(_SCRIPT)

    def hit(self, rules: Sequence[RateRule]) -> RateDecision:
        if not rules:
            return RateDecision(allowed=True)
        args: list[str | int] = [uuid.uuid4().hex]
        for rule in rules:
            args += [rule.limit, rule.window_seconds * 1000]
        try:
            wait_ms = int(self._script(keys=[rule.key for rule in rules], args=args))
        except RedisError:
            logger.warning("Rate limiter unavailable; allowing the request.", exc_info=True)
            return RateDecision(allowed=True)
        if wait_ms <= 0:
            return RateDecision(allowed=True)
        return RateDecision(allowed=False, retry_after_seconds=retry_after_seconds(wait_ms))
