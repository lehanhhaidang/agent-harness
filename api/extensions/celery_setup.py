"""Celery wiring: broker configuration, queues, and the per-process service container.

Tasks run in worker processes. Each process builds the application services
once (in `worker_process_init`) and tasks read them through `task_services()`.
"""

from celery import Celery
from celery.signals import worker_process_init
from kombu import Queue

from adapters.queue.names import (
    CELERY_APP_NAME,
    DEFAULT_QUEUE,
    TASK_APPROVALS_EXPIRE,
    TASK_WORKFLOW_TICK,
)
from configs import DawkeepSettings
from extensions.application_services import ApplicationServices, build_application_services

QUEUES = (DEFAULT_QUEUE,)
TASK_MODULES = [
    "tasks.system",
    "tasks.chat",
    "tasks.ingestion",
    "tasks.knowledge_graph",
    "tasks.evaluation",
    "tasks.approvals",
    "tasks.workflows",
    "tasks.channels",
]
EXPIRE_APPROVALS_SECONDS = 60
WORKFLOW_TICK_SECONDS = 60
RESULT_EXPIRES_SECONDS = 3600
BEAT_SCHEDULE = {
    "expire-approvals": {
        "task": TASK_APPROVALS_EXPIRE,
        "schedule": EXPIRE_APPROVALS_SECONDS,
        # A message no worker picked up before the next one is dropped, so they do not pile up.
        "options": {"queue": DEFAULT_QUEUE, "expires": EXPIRE_APPROVALS_SECONDS},
    },
    "workflows-tick": {
        "task": TASK_WORKFLOW_TICK,
        "schedule": WORKFLOW_TICK_SECONDS,
        "options": {"queue": DEFAULT_QUEUE, "expires": WORKFLOW_TICK_SECONDS},
    },
}


class _ServiceHolder:
    services: ApplicationServices | None = None


def task_services() -> ApplicationServices:
    """Services for the current worker process. Raises if the worker did not initialize them."""
    if _ServiceHolder.services is None:
        raise RuntimeError("worker services are not initialized; start workers through celery_app")
    return _ServiceHolder.services


def init_task_services(settings: DawkeepSettings) -> None:
    _ServiceHolder.services = build_application_services(settings)


def build_celery(settings: DawkeepSettings) -> Celery:
    """Celery app with Redis as broker and result backend.

    Tasks are acknowledged after they finish and re-queued if a worker dies, so
    every task must be idempotent.
    """
    celery = Celery(CELERY_APP_NAME, broker=settings.REDIS_URL, backend=settings.REDIS_URL, include=TASK_MODULES)
    celery.conf.update(
        task_default_queue=DEFAULT_QUEUE,
        task_queues=[Queue(name) for name in QUEUES],
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        result_expires=RESULT_EXPIRES_SECONDS,
        broker_connection_retry_on_startup=True,
        timezone="UTC",
        beat_schedule=BEAT_SCHEDULE,
    )

    @worker_process_init.connect(weak=False)
    def _init_worker_process(**_: object) -> None:
        init_task_services(settings)

    return celery
