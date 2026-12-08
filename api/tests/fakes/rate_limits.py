"""In-memory rate limit fakes for unit tests."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from libs.caller import DeploymentId, WorkspaceId
from libs.rate_limits import RateDecision, RateRule, retry_after_seconds
from services.chat.contracts import Owner
from services.deployments.contracts import RateLimitValues


@dataclass
class OpenGate:
    """Admits everything and records what it was asked."""

    messages: list[Owner] = field(default_factory=list)
    session_starts: list[tuple[WorkspaceId, DeploymentId, str]] = field(default_factory=list)

    def check_message(self, owner: Owner, *, api_key_id: UUID | None = None) -> None:
        self.messages.append(owner)

    def check_session_start(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, client_ip: str) -> None:
        self.session_starts.append((workspace_id, deployment_id, client_ip))


@dataclass
class InMemoryRateLimiter:
    """Same contract as the Redis limiter: all rules checked, recorded only when all allow."""

    now_ms: Callable[[], int]
    entries: dict[str, list[int]] = field(default_factory=dict)

    def hit(self, rules: Sequence[RateRule]) -> RateDecision:
        now = self.now_ms()
        wait = 0
        for rule in rules:
            window = rule.window_seconds * 1000
            kept = [t for t in self.entries.get(rule.key, []) if t > now - window]
            self.entries[rule.key] = kept
            if len(kept) >= rule.limit:
                wait = max(wait, kept[0] + window - now, 1)
        if wait:
            return RateDecision(allowed=False, retry_after_seconds=retry_after_seconds(wait))
        for rule in rules:
            self.entries.setdefault(rule.key, []).append(now)
        return RateDecision(allowed=True)


@dataclass
class FakeRateLimitSource:
    limits: RateLimitValues = field(default_factory=RateLimitValues)
    active_runs: int = 0
    asked_since: list[datetime] = field(default_factory=list)

    def deployment_limits(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> RateLimitValues:
        return self.limits

    def count_active_runs(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, started_after: datetime) -> int:
        self.asked_since.append(started_after)
        return self.active_runs
