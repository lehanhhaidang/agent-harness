"""Health use case.

The health check reports whether the process is up. Dependency checks (database,
Redis) are added as ports when those adapters exist.
"""

from dataclasses import dataclass
from enum import StrEnum


class HealthState(StrEnum):
    OK = "ok"


@dataclass(frozen=True, slots=True)
class HealthReport:
    """Result of a health check."""

    name: str
    version: str
    state: HealthState


@dataclass(frozen=True, slots=True)
class HealthService:
    """Reports process health.

    Preconditions: none. Side effects: none. Never raises.
    """

    name: str
    version: str

    def check(self) -> HealthReport:
        return HealthReport(name=self.name, version=self.version, state=HealthState.OK)
