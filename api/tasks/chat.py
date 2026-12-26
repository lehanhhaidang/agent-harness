"""Chat run task. Idempotent: the use case claims the run, so a redelivered task does nothing."""

import logging
from uuid import UUID

from celery import Task, shared_task

from adapters.queue.names import TASK_CHAT_COMPACT, TASK_CHAT_RESUME, TASK_CHAT_RUN
from extensions.application_services import ApplicationServices
from extensions.celery_setup import task_services
from services.chat.contracts import RunId
from tasks.base import DawkeepTask

logger = logging.getLogger(__name__)

RESUME_RETRY_SECONDS = 30
RESUME_MAX_RETRIES = 40


@shared_task(base=DawkeepTask, name=TASK_CHAT_RUN)
def run_chat(run_id: str) -> None:
    services = task_services()
    run = RunId(UUID(run_id))
    try:
        answer_message(services, run)
    except Exception:
        # Adapter boundary: any unexpected failure still ends the run with one terminal error event.
        logger.exception("chat run %s failed unexpectedly", run_id)
        services.chat_runs.fail_unexpectedly(run)
        raise
    finally:
        _reply_in_channel(services, run)


@shared_task(base=DawkeepTask, bind=True, name=TASK_CHAT_RESUME, max_retries=RESUME_MAX_RETRIES)
def resume_chat(self: Task, run_id: str) -> None:
    """Continue a run after its approvals (spec P3-07). Idempotent: the use case claims the paused run.

    When the run is locked, its worker is busy with it or died; trying again later covers both.
    """
    services = task_services()
    run = RunId(UUID(run_id))
    try:
        resumed = services.chat_runs.resume(run)
    finally:
        _reply_in_channel(services, run)
    if not resumed:
        raise self.retry(countdown=RESUME_RETRY_SECONDS)


@shared_task(base=DawkeepTask, name=TASK_CHAT_COMPACT)
def compact_conversation(run_id: str) -> None:
    """Summarize the older turns of a finished run's conversation (spec P4-15). Not retried: the next answer asks
    again."""
    task_services().chat_memory.compact(RunId(UUID(run_id)))


def answer_message(services: ApplicationServices, run: RunId) -> None:
    """A message to a workflow's bot starts the workflow; every other one is answered by its agent."""
    if not services.workflow_chats.take(run):
        services.chat_runs.execute(run)


def _reply_in_channel(services: ApplicationServices, run: RunId) -> None:
    """Send the answer of a run that came from Telegram or Discord. The run already ended, so a failure here is only
    logged."""
    try:
        services.channel_chat.deliver(run)
    except Exception:
        logger.exception("chat run %s ended but its channel reply failed", run)
