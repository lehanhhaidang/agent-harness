"""System tasks used to check that workers run and see the composition root."""

from celery import shared_task

from extensions.celery_setup import task_services
from tasks.base import DawkeepTask


@shared_task(base=DawkeepTask, name="system.ping")
def ping() -> str:
    """Return the health state as seen from a worker. Idempotent, no side effects."""
    return task_services().health.check().state.value
