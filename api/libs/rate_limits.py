"""Rate limiting port shared by the chat and admission services.

A request names every counter it must pass (`RateRule`); the limiter checks them all and records the
request in all of them only when every one allows it, so a refused request consumes no slot anywhere.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

UNLIMITED = 0
"""A limit of 0 means no limit."""
RATE_LIMIT_PREFIX = "ratelimit"
RATE_LIMIT_WINDOW_SECONDS = 60


def rate_limit_key(workspace_id: object, scope: str, *parts: object) -> str:
    """Tenant-scoped rate-limit key: `ratelimit:{workspace_id}:{scope}:{parts...}`."""
    return ":".join((RATE_LIMIT_PREFIX, str(workspace_id), scope, *(str(part) for part in parts)))


@dataclass(frozen=True, slots=True)
class RateRule:
    """At most `limit` requests within any `window_seconds` for `key`. Invariant: `limit` > 0."""

    key: str
    limit: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateDecision:
    allowed: bool
    retry_after_seconds: int = 0
    """Whole seconds until the request would be allowed; at least 1 when refused."""


class RateLimiter(Protocol):
    def hit(self, rules: Sequence[RateRule]) -> RateDecision:
        """Check every rule and record the request in all of them only when all allow it."""
        ...


class RateLimitedError(Exception):
    """Too many requests for one of the request's counters."""

    message = "Too many requests. Try again shortly."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(self.message)
        self.retry_after_seconds = max(1, retry_after_seconds)


class TooManyActiveRunsError(Exception):
    """The deployment is already generating as many answers as it allows at once."""

    message = "The assistant is busy. Try again shortly."
    retry_after_seconds = 5


def effective_limit(value: int | None, default: int, ceiling: int) -> int:
    """The limit in force. `value` None: the suggested default; 0: no limit of its own. A ceiling of 0 is no ceiling.

    The result never exceeds a set ceiling, and is `UNLIMITED` only when neither the value nor the ceiling limits.
    """
    chosen = default if value is None else value
    if ceiling == UNLIMITED:
        return chosen
    if chosen == UNLIMITED:
        return ceiling
    return min(chosen, ceiling)


def retry_after_seconds(milliseconds: int) -> int:
    return max(1, math.ceil(milliseconds / 1000))
