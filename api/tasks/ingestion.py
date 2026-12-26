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
TRANSIENT_RETRY_MAX = 5
TRANSIENT_RETRY_BASE_SECONDS = 60
TRANSIENT_RETRY_MAX_SECONDS = 300


def transient_retry_countdown(transient_retries: int) -> int:
    """Bounded exponential backoff between Celery retries after a prolonged provider rate limit."""
    return min(TRANSIENT_RETRY_BASE_SECONDS * (2**transient_retries), TRANSIENT_RETRY_MAX_SECONDS)


@shared_task(
    base=HarnessTask,
    bind=True,
    name=TASK_INDEX_DOCUMENT,
    max_retries=BUSY_MAX_RETRIES + TRANSIENT_RETRY_MAX,
)
def index_document(
    self: Task,
    workspace_id: str,
    knowledge_base_id: str,
    document_id: str,
    *,
    transient_retries: int = 0,
) -> str:
    services = task_services()
    ids = (WorkspaceId(UUID(workspace_id)), KnowledgeBaseId(UUID(knowledge_base_id)), DocumentId(UUID(document_id)))
    # Only a task whose worker died comes back this way; a retry is a new message.
    if (self.request.delivery_info or {}).get("redelivered"):
        logger.warning("the worker indexing document %s was lost", document_id)
        if not services.indexing.take_over(*ids):
            return IndexOutcome.FAILED.value
    try:
        outcome = services.indexing.index(*ids, allow_transient_retry=transient_retries < TRANSIENT_RETRY_MAX)
    except Exception:
        # Adapter boundary: an unexpected failure still leaves the document in `error` with a message.
        logger.exception("indexing document %s failed unexpectedly", document_id)
        services.indexing.fail_unexpectedly(*ids)
        raise
    if outcome is IndexOutcome.INDEXED:
        services.knowledge_graphs.document_indexed(ids[0], ids[1])
    if outcome is IndexOutcome.BUSY:
        raise self.retry(countdown=BUSY_RETRY_SECONDS)
    if outcome is IndexOutcome.RETRY:
        countdown = transient_retry_countdown(transient_retries)
        logger.warning(
            "indexing document %s hit transient provider error (%s/%s); retrying in %ss",
            document_id,
            transient_retries + 1,
            TRANSIENT_RETRY_MAX,
            countdown,
        )
        raise self.retry(
            countdown=countdown,
            args=(workspace_id, knowledge_base_id, document_id),
            kwargs={"transient_retries": transient_retries + 1},
        )
    logger.info("indexing document %s: %s", document_id, outcome.value)
    return outcome.value
