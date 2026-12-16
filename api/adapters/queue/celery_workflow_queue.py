"""Queue workflow runs for Celery workers (spec P4-05, item 11)."""

from celery import Celery

from services.workflows.run_contracts import WorkflowRunId

WORKFLOW_RUN_TASK = "workflows.advance"
WORKFLOW_QUEUE = "default"


class CeleryWorkflowQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery("harness-api", broker=broker_url)

    def enqueue(self, run_id: WorkflowRunId) -> None:
        """Its own task id each time: one run may wait and continue several times."""
        self._celery.send_task(WORKFLOW_RUN_TASK, args=[str(run_id)], queue=WORKFLOW_QUEUE)
