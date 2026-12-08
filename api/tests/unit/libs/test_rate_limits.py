"""Effective limits under the two-tier rule (spec P2-05 examples 1 and 2)."""

import pytest

from libs.rate_limits import UNLIMITED, RateLimitedError, effective_limit, retry_after_seconds
from services.deployments.contracts import (
    SUGGESTED_RATE_LIMITS,
    RateLimitCeilings,
    RateLimitValues,
    effective_rate_limits,
)


@pytest.mark.parametrize(
    ("value", "default", "ceiling", "expected"),
    [
        (None, 20, UNLIMITED, 20),  # unsaved: the suggested default
        (None, 20, 10, 10),  # a default above the ceiling is lowered to it
        (10, 20, 60, 10),  # a saved value within the ceiling
        (0, 300, UNLIMITED, UNLIMITED),  # no own limit and no ceiling: unlimited
        (0, 300, 500, 500),  # no own limit: the ceiling applies
        (5, 20, UNLIMITED, 5),
    ],
)
def test_effective_limit(value: int | None, default: int, ceiling: int, expected: int) -> None:
    assert effective_limit(value, default, ceiling) == expected


def test_unsaved_deployment_gets_the_suggested_defaults() -> None:
    assert effective_rate_limits(RateLimitValues(), RateLimitCeilings()) == SUGGESTED_RATE_LIMITS
    assert (SUGGESTED_RATE_LIMITS.messages_per_end_user_per_minute, SUGGESTED_RATE_LIMITS.max_active_runs) == (20, 20)


def test_retry_after_is_whole_seconds_and_at_least_one() -> None:
    assert [retry_after_seconds(ms) for ms in (1, 999, 1000, 1001, 59_000)] == [1, 1, 1, 2, 59]
    assert RateLimitedError(0).retry_after_seconds == 1
