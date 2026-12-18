"""Chat run task. Idempotent: the use case claims the run, so a redelivered task does nothing."""

import logging
from uuid import UUID

from celery import Task, shared_task

from extensions.celery_setup import task_services
from services.chat.contracts import RunId
from tasks.base import HarnessTask

logger = logging.getLogger(__name__)

RESUME_RETRY_SECONDS = 30
RESUME_MAX_RETRIES = 40


@shared_task(base=HarnessTask, name="chat.run")
def run_chat(run_id: str) -> None:
    services = task_services()
    run = RunId(UUID(run_id))
    try:
        services.chat_runs.execute(run)
    except Exception:
        # Adapter boundary: any unexpected failure still ends the run with one terminal error event.
        logger.exception("chat run %s failed unexpectedly", run_id)
        services.chat_runs.fail_unexpectedly(run)
        raise


@shared_task(base=HarnessTask, bind=True, name="chat.resume", max_retries=RESUME_MAX_RETRIES)
def resume_chat(self: Task, run_id: str) -> None:
    """Continue a run after its approvals (spec P3-07). Idempotent: the use case claims the paused run.

    When the run is locked, its worker is busy with it or died; trying again later covers both.
    """
    services = task_services()
    run = RunId(UUID(run_id))
    if not services.chat_runs.resume(run):
        raise self.retry(countdown=RESUME_RETRY_SECONDS)
    services.channel_chat.deliver_resumed_run(run)
