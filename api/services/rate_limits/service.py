"""Enforce per-deployment rate limits on chat messages and public session starts.

Invariants:
- Every Redis key carries the workspace: `ratelimit:{workspace_id}:{scope}:{id}`; IP keys hold a SHA-256 digest.
- The active-run cap is checked before the counters, so a request it refuses consumes no counter slot.
- Runs older than `STALE_RUN_SECONDS` that never ended no longer count, so a crashed worker cannot block a
  deployment forever.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from libs.caller import DeploymentId, WorkspaceId
from libs.rate_limits import (
    RATE_LIMIT_WINDOW_SECONDS,
    UNLIMITED,
    RateLimitedError,
    RateLimiter,
    RateRule,
    TooManyActiveRunsError,
    rate_limit_key,
)
from services.chat.contracts import Owner
from services.deployments.contracts import RateLimitCeilings, effective_rate_limits
from services.rate_limits.contracts import RateLimitSource

STALE_RUN_SECONDS = 10 * 60


@dataclass(frozen=True, slots=True)
class RateLimitService:
    source: RateLimitSource
    limiter: RateLimiter
    ceilings: Callable[[], RateLimitCeilings]
    clock: Callable[[], datetime]
    stale_run_seconds: int = STALE_RUN_SECONDS

    def check_message(self, owner: Owner, *, api_key_id: UUID | None = None) -> None:
        """Raises `TooManyActiveRunsError` or `RateLimitedError`; records the message when allowed."""
        limits = effective_rate_limits(
            self.source.deployment_limits(owner.workspace_id, owner.deployment_id), self.ceilings()
        )
        if limits.max_active_runs != UNLIMITED:
            since = self.clock() - timedelta(seconds=self.stale_run_seconds)
            active = self.source.count_active_runs(owner.workspace_id, owner.deployment_id, since)
            if active >= limits.max_active_runs:
                raise TooManyActiveRunsError
        rules = []
        if limits.messages_per_end_user_per_minute != UNLIMITED:
            rules.append(
                RateRule(
                    rate_limit_key(owner.workspace_id, "end_user", owner.end_user_id),
                    limits.messages_per_end_user_per_minute,
                    RATE_LIMIT_WINDOW_SECONDS,
                )
            )
        if limits.messages_per_deployment_per_minute != UNLIMITED:
            rules.append(
                RateRule(
                    rate_limit_key(owner.workspace_id, "deployment", owner.deployment_id),
                    limits.messages_per_deployment_per_minute,
                    RATE_LIMIT_WINDOW_SECONDS,
                )
            )
        if api_key_id is not None and limits.messages_per_api_key_per_minute != UNLIMITED:
            rules.append(
                RateRule(
                    rate_limit_key(owner.workspace_id, "api_key", api_key_id),
                    limits.messages_per_api_key_per_minute,
                    RATE_LIMIT_WINDOW_SECONDS,
                )
            )
        decision = self.limiter.hit(rules)
        if not decision.allowed:
            raise RateLimitedError(decision.retry_after_seconds)

    def check_session_start(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, client_ip: str) -> None:
        """Raises `RateLimitedError`; records the session start when allowed."""
        limits = effective_rate_limits(self.source.deployment_limits(workspace_id, deployment_id), self.ceilings())
        if limits.session_starts_per_ip_per_minute == UNLIMITED:
            return
        digest = hashlib.sha256(client_ip.encode()).hexdigest()
        rule = RateRule(
            rate_limit_key(workspace_id, "session_ip", deployment_id, digest),
            limits.session_starts_per_ip_per_minute,
            RATE_LIMIT_WINDOW_SECONDS,
        )
        decision = self.limiter.hit([rule])
        if not decision.allowed:
            raise RateLimitedError(decision.retry_after_seconds)
