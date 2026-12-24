"""Queue the generation of question sets for Celery workers. The API sends tasks by name only."""

from celery import Celery

from adapters.queue.names import CELERY_APP_NAME, DEFAULT_QUEUE, TASK_GENERATE_QUESTIONS
from libs.caller import WorkspaceId
from services.evaluation.run_contracts import QuestionSetId


class CeleryGenerationQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        self._celery.send_task(TASK_GENERATE_QUESTIONS, args=[str(workspace_id), str(set_id)], queue=DEFAULT_QUEUE)
