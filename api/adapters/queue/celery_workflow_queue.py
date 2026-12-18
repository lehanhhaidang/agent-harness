"""Queue workflow runs for Celery workers (spec P4-05, item 11)."""

from celery import Celery

from adapters.queue.names import CELERY_APP_NAME, DEFAULT_QUEUE, TASK_WORKFLOW_ADVANCE
from services.workflows.run_contracts import WorkflowRunId


class CeleryWorkflowQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue(self, run_id: WorkflowRunId) -> None:
        """Its own task id each time: one run may wait and continue several times."""
        self._celery.send_task(TASK_WORKFLOW_ADVANCE, args=[str(run_id)], queue=DEFAULT_QUEUE)

    def enqueue_later(self, run_id: WorkflowRunId, seconds: float) -> None:
        """Continue a waiting run after `seconds`, such as a send retried later (spec P4-08, item 11)."""
        self._celery.send_task(TASK_WORKFLOW_ADVANCE, args=[str(run_id)], queue=DEFAULT_QUEUE, countdown=seconds)
