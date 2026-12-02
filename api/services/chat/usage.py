"""Basic usage statistics for admins: messages and tokens per day."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from libs.caller import AdminCaller, AppId, WorkspaceId

MAX_DAYS = 365


@dataclass(frozen=True, slots=True)
class DailyUsage:
    day: date
    messages: int
    failed: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int


class UsageStore(Protocol):
    def daily(self, workspace_id: WorkspaceId, app_id: AppId, since: datetime) -> list[DailyUsage]:
        """Totals per UTC day for finished runs created at or after `since`, oldest day first."""
        ...


@dataclass(frozen=True, slots=True)
class UsageService:
    store: UsageStore
    clock: Callable[[], datetime]

    def daily(self, caller: AdminCaller, app_id: AppId, days: int) -> list[DailyUsage]:
        """`days` is clamped to 1..365. Apps of another workspace report nothing."""
        span = min(max(days, 1), MAX_DAYS)
        start = (self.clock() - timedelta(days=span - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return self.store.daily(caller.workspace_id, app_id, start)
