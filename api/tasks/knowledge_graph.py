"""Bring a knowledge base's graph up to date, one document per task. Idempotent: each run looks for what differs."""

from uuid import UUID

from celery import Task, shared_task

from adapters.queue.names import TASK_SYNC_GRAPH
from extensions.celery_setup import task_services
from libs.caller import WorkspaceId
from services.knowledge.contracts import KnowledgeBaseId
from services.knowledge_graph.contracts import GraphEngineError, SyncOutcome
from tasks.base import DawkeepTask

BUSY_RETRY_SECONDS = 60
MAX_BUSY_RETRIES = 24 * 60
FAILURE_RETRY_SECONDS = 300
MAX_FAILURE_RETRIES = 5


@shared_task(base=DawkeepTask, bind=True, name=TASK_SYNC_GRAPH, max_retries=MAX_BUSY_RETRIES + MAX_FAILURE_RETRIES)
def sync_graph(self: Task, workspace_id: str, knowledge_base_id: str, *, failures: int = 0) -> str:
    graphs = task_services().knowledge_graphs
    ids = (WorkspaceId(UUID(workspace_id)), KnowledgeBaseId(UUID(knowledge_base_id)))
    try:
        outcome = graphs.sync_next(*ids)
    except GraphEngineError as error:
        if failures >= MAX_FAILURE_RETRIES:
            raise
        raise self.retry(
            exc=error,
            countdown=FAILURE_RETRY_SECONDS,
            args=(workspace_id, knowledge_base_id),
            kwargs={"failures": failures + 1},
        ) from error
    if outcome is SyncOutcome.BUSY:
        raise self.retry(countdown=BUSY_RETRY_SECONDS)
    if outcome is SyncOutcome.MORE:
        # A new task per document lets chats and other work in between.
        graphs.queue.enqueue(*ids)
    return outcome.value
