"""Queue document indexing for Celery workers. The API sends tasks by name only."""

from celery import Celery

from libs.caller import WorkspaceId
from services.knowledge.contracts import DocumentId, KnowledgeBaseId

INDEX_TASK = "knowledge.index_document"
INDEX_QUEUE = "default"


class CeleryIndexQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery("agent-harness-api", broker=broker_url)

    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        self._celery.send_task(INDEX_TASK, args=[str(workspace_id), str(kb_id), str(doc_id)], queue=INDEX_QUEUE)
