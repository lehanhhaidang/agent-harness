"""Document indexing task. Idempotent: the use case skips a document already indexed at its version."""

import logging
from uuid import UUID

from celery import Task, shared_task

from adapters.queue.names import TASK_INDEX_DOCUMENT
from extensions.celery_setup import task_services
from libs.caller import WorkspaceId
from services.ingestion.indexing import IndexOutcome
from services.knowledge.contracts import DocumentId, KnowledgeBaseId
from tasks.base import HarnessTask

logger = logging.getLogger(__name__)

BUSY_RETRY_SECONDS = 30
BUSY_MAX_RETRIES = 40


@shared_task(base=HarnessTask, bind=True, name=TASK_INDEX_DOCUMENT, max_retries=BUSY_MAX_RETRIES)
def index_document(self: Task, workspace_id: str, knowledge_base_id: str, document_id: str) -> str:
    services = task_services()
    ids = (WorkspaceId(UUID(workspace_id)), KnowledgeBaseId(UUID(knowledge_base_id)), DocumentId(UUID(document_id)))
    try:
        outcome = services.indexing.index(*ids)
    except Exception:
        # Adapter boundary: an unexpected failure still leaves the document in `error` with a message.
        logger.exception("indexing document %s failed unexpectedly", document_id)
        services.indexing.fail_unexpectedly(*ids)
        raise
    if outcome is IndexOutcome.BUSY:
        raise self.retry(countdown=BUSY_RETRY_SECONDS)
    logger.info("indexing document %s: %s", document_id, outcome.value)
    return outcome.value
