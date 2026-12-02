"""Chat run task. Idempotent: the use case claims the run, so a redelivered task does nothing."""

import logging
from uuid import UUID

from celery import shared_task

from extensions.celery_setup import task_services
from services.chat.contracts import RunId
from tasks.base import HarnessTask

logger = logging.getLogger(__name__)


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
