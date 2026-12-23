"""Queue knowledge graph syncs for Celery workers. The API sends tasks by name only."""

from celery import Celery

from adapters.queue.names import CELERY_APP_NAME, DEFAULT_QUEUE, TASK_SYNC_GRAPH
from libs.caller import WorkspaceId
from services.knowledge.contracts import KnowledgeBaseId


class CeleryGraphQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        self._celery.send_task(TASK_SYNC_GRAPH, args=[str(workspace_id), str(kb_id)], queue=DEFAULT_QUEUE)
