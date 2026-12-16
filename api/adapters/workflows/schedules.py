"""Cron expressions for workflow schedules (spec P4-05, item 4), with croniter (MIT, maintained by the Pallets
community)."""

from datetime import datetime
from zoneinfo import ZoneInfo

from croniter import croniter


class CroniterSchedules:
    def valid(self, cron: str) -> bool:
        return bool(croniter.is_valid(cron.strip()))

    def next_after(self, cron: str, timezone: str, after: datetime) -> datetime:
        local = after.astimezone(ZoneInfo(timezone))
        return croniter(cron.strip(), local).get_next(datetime)
