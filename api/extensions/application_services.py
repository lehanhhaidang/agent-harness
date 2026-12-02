"""Composition root.

The only place that reads settings, chooses adapter implementations, and
constructs application services. Transport handlers and Celery tasks receive the
built container; nothing else constructs services or adapters.
"""

from dataclasses import dataclass

from configs import HarnessSettings
from services.system.health import HealthService


@dataclass(frozen=True, slots=True)
class ApplicationServices:
    """Every use case the transport layer and tasks may call, built once per process."""

    health: HealthService


def build_application_services(settings: HarnessSettings) -> ApplicationServices:
    return ApplicationServices(
        health=HealthService(name=settings.APP_NAME, version=settings.APP_VERSION),
    )
