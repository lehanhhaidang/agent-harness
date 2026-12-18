"""Queue document indexing for Celery workers. The API sends tasks by name only."""

from celery import Celery

from adapters.queue.names import CELERY_APP_NAME, DEFAULT_QUEUE, TASK_INDEX_DOCUMENT
from libs.caller import WorkspaceId
from services.knowledge.contracts import DocumentId, KnowledgeBaseId


class CeleryIndexQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        self._celery.send_task(
            TASK_INDEX_DOCUMENT, args=[str(workspace_id), str(kb_id), str(doc_id)], queue=DEFAULT_QUEUE
        )
