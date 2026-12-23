"""Rate limit enforcement on messages and session starts (spec P2-05 examples 3, 4, 5, 7, 11)."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from libs.rate_limits import RateLimitedError, TooManyActiveRunsError
from services.chat.contracts import Owner
from services.deployments.contracts import RateLimitCeilings, RateLimitValues
from services.rate_limits.service import STALE_RUN_SECONDS, RateLimitService
from tests.fakes.rate_limits import FakeRateLimitSource, InMemoryRateLimiter

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
WORKSPACE = WorkspaceId(uuid4())
APP = AppId(uuid4())
DEPLOYMENT = DeploymentId(uuid4())


class Clock:
    def __init__(self) -> None:
        self.ms = 1_000_000

    def advance(self, seconds: float) -> None:
        self.ms += int(seconds * 1000)


def owner(end_user: EndUserId | None = None, deployment: DeploymentId = DEPLOYMENT) -> Owner:
    return Owner(
        workspace_id=WORKSPACE, app_id=APP, deployment_id=deployment, end_user_id=end_user or EndUserId(uuid4())
    )


def build(
    limits: RateLimitValues, *, active_runs: int = 0, ceilings: RateLimitCeilings | None = None
) -> tuple[RateLimitService, FakeRateLimitSource, InMemoryRateLimiter, Clock]:
    clock = Clock()
    source = FakeRateLimitSource(limits=limits, active_runs=active_runs)
    limiter = InMemoryRateLimiter(now_ms=lambda: clock.ms)
    service = RateLimitService(
        source=source, limiter=limiter, ceilings=lambda: ceilings or RateLimitCeilings(), clock=lambda: NOW
    )
    return service, source, limiter, clock


def test_end_user_sending_too_fast_is_refused_with_retry_after() -> None:
    service, _, _, clock = build(RateLimitValues(messages_per_end_user_per_minute=2))
    alice = owner()

    service.check_message(alice)
    clock.advance(5)
    service.check_message(alice)
    clock.advance(5)
    with pytest.raises(RateLimitedError) as refused:
        service.check_message(alice)

    assert refused.value.retry_after_seconds == 50
    service.check_message(owner())  # another end user is unaffected
    clock.advance(50)
    service.check_message(alice)  # the oldest left the window


def test_a_refused_message_consumes_no_slot_anywhere() -> None:
    service, _, limiter, _ = build(
        RateLimitValues(messages_per_end_user_per_minute=2, messages_per_deployment_per_minute=3)
    )
    alice, bob = owner(), owner()
    service.check_message(alice)
    service.check_message(alice)
    service.check_message(bob)

    with pytest.raises(RateLimitedError):
        service.check_message(alice)

    assert sorted(len(entries) for entries in limiter.entries.values()) == [1, 2, 3]


def test_busy_deployment_refuses_with_too_many_active_runs_before_counting() -> None:
    service, source, limiter, _ = build(RateLimitValues(max_active_runs=20), active_runs=20)

    with pytest.raises(TooManyActiveRunsError) as refused:
        service.check_message(owner())

    assert refused.value.retry_after_seconds == 5
    assert limiter.entries == {}
    assert source.asked_since == [NOW - timedelta(seconds=STALE_RUN_SECONDS)]

    source.active_runs = 19
    service.check_message(owner())


def test_zero_means_no_limit_of_its_own_and_the_ceiling_still_applies() -> None:
    service, _, _, _ = build(
        RateLimitValues(messages_per_end_user_per_minute=0, max_active_runs=0),
        active_runs=1000,
        ceilings=RateLimitCeilings(messages_per_end_user_per_minute=1),
    )
    alice = owner()
    service.check_message(alice)
    with pytest.raises(RateLimitedError):
        service.check_message(alice)


def test_session_starts_are_counted_per_ip_and_per_deployment() -> None:
    service, _, limiter, _ = build(RateLimitValues(session_starts_per_ip_per_minute=2))
    other = DeploymentId(uuid4())

    service.check_session_start(WORKSPACE, DEPLOYMENT, "203.0.113.7")
    service.check_session_start(WORKSPACE, DEPLOYMENT, "203.0.113.7")
    with pytest.raises(RateLimitedError):
        service.check_session_start(WORKSPACE, DEPLOYMENT, "203.0.113.7")
    service.check_session_start(WORKSPACE, other, "203.0.113.7")
    service.check_session_start(WORKSPACE, DEPLOYMENT, "198.51.100.1")

    digest = hashlib.sha256(b"203.0.113.7").hexdigest()
    assert f"ratelimit:{WORKSPACE}:session_ip:{DEPLOYMENT}:{digest}" in limiter.entries
    assert not any("203.0.113.7" in key for key in limiter.entries)


def test_message_keys_carry_the_workspace() -> None:
    service, _, limiter, _ = build(RateLimitValues())
    alice = owner()

    service.check_message(alice)

    assert set(limiter.entries) == {
        f"ratelimit:{WORKSPACE}:end_user:{alice.end_user_id}",
        f"ratelimit:{WORKSPACE}:deployment:{DEPLOYMENT}",
    }


def test_messages_through_an_api_key_count_against_the_key() -> None:
    service, _, limiter, _ = build(RateLimitValues(messages_per_api_key_per_minute=1))
    key = uuid4()

    service.check_message(owner(), api_key_id=key)
    with pytest.raises(RateLimitedError):
        service.check_message(owner(), api_key_id=key)  # another end user, same key
    service.check_message(owner(), api_key_id=uuid4())
    service.check_message(owner())  # widget messages have no key

    assert f"ratelimit:{WORKSPACE}:api_key:{key}" in limiter.entries
