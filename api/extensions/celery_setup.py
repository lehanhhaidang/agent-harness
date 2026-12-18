"""Celery wiring: broker configuration, queues, and the per-process service container.

Tasks run in worker processes. Each process builds the application services
once (in `worker_process_init`) and tasks read them through `task_services()`.
"""

from celery import Celery
from celery.signals import worker_process_init
from kombu import Queue

from configs import HarnessSettings
from extensions.application_services import ApplicationServices, build_application_services

DEFAULT_QUEUE = "default"
QUEUES = (DEFAULT_QUEUE,)
TASK_MODULES = [
    "tasks.system",
    "tasks.chat",
    "tasks.ingestion",
    "tasks.approvals",
    "tasks.workflows",
    "tasks.channels",
]
EXPIRE_APPROVALS_SECONDS = 60
BEAT_SCHEDULE = {
    "expire-approvals": {
        "task": "approvals.expire",
        "schedule": EXPIRE_APPROVALS_SECONDS,
        # A message no worker picked up before the next one is dropped, so they do not pile up.
        "options": {"queue": DEFAULT_QUEUE, "expires": EXPIRE_APPROVALS_SECONDS},
    },
    "workflows-tick": {
        "task": "workflows.tick",
        "schedule": EXPIRE_APPROVALS_SECONDS,
        "options": {"queue": DEFAULT_QUEUE, "expires": EXPIRE_APPROVALS_SECONDS},
    },
}


class _ServiceHolder:
    services: ApplicationServices | None = None


def task_services() -> ApplicationServices:
    """Services for the current worker process. Raises if the worker did not initialize them."""
    if _ServiceHolder.services is None:
        raise RuntimeError("worker services are not initialized; start workers through celery_app")
    return _ServiceHolder.services


def init_task_services(settings: HarnessSettings) -> None:
    _ServiceHolder.services = build_application_services(settings)


def build_celery(settings: HarnessSettings) -> Celery:
    """Celery app with Redis as broker and result backend.

    Tasks are acknowledged after they finish and re-queued if a worker dies, so
    every task must be idempotent.
    """
    celery = Celery("harness", broker=settings.REDIS_URL, backend=settings.REDIS_URL, include=TASK_MODULES)
    celery.conf.update(
        task_default_queue=DEFAULT_QUEUE,
        task_queues=[Queue(name) for name in QUEUES],
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        result_expires=3600,
        broker_connection_retry_on_startup=True,
        timezone="UTC",
        beat_schedule=BEAT_SCHEDULE,
    )

    @worker_process_init.connect(weak=False)
    def _init_worker_process(**_: object) -> None:
        init_task_services(settings)

    return celery
