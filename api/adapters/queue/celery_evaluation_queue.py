"""Queue evaluations for Celery workers. The API sends tasks by name only."""

from celery import Celery

from adapters.queue.names import CELERY_APP_NAME, DEFAULT_QUEUE, TASK_ADVANCE_EVALUATION
from libs.caller import WorkspaceId
from services.evaluation.run_contracts import EvaluationId


class CeleryEvaluationQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        self._celery.send_task(
            TASK_ADVANCE_EVALUATION, args=[str(workspace_id), str(evaluation_id)], queue=DEFAULT_QUEUE
        )
