"""Work through an evaluation, a few answers per task. Idempotent: each task takes the answers still missing."""

import logging
from uuid import UUID

from celery import Task, shared_task

from adapters.queue.names import TASK_ADVANCE_EVALUATION
from extensions.celery_setup import task_services
from libs.caller import WorkspaceId
from services.evaluation.run_contracts import EvaluationId
from services.evaluation.worker import Progress
from tasks.base import HarnessTask

logger = logging.getLogger(__name__)

BUSY_RETRY_SECONDS = 60
MAX_BUSY_RETRIES = 60


@shared_task(base=HarnessTask, bind=True, name=TASK_ADVANCE_EVALUATION, max_retries=MAX_BUSY_RETRIES)
def advance_evaluation(self: Task, workspace_id: str, evaluation_id: str) -> str:
    worker = task_services().evaluation_worker
    ids = (WorkspaceId(UUID(workspace_id)), EvaluationId(UUID(evaluation_id)))
    try:
        progress = worker.advance(*ids)
    except Exception:
        logger.exception("evaluation %s failed unexpectedly", evaluation_id)
        worker.fail_unexpectedly(*ids)
        raise
    if progress is Progress.BUSY:
        raise self.retry(countdown=BUSY_RETRY_SECONDS)
    if progress is Progress.MORE:
        # A new task per few answers lets chats and other work in between.
        worker.queue.enqueue(*ids)
    return progress.value
