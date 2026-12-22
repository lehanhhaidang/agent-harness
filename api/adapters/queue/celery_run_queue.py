"""Queue chat runs for Celery workers.

The API only sends tasks by name, so it needs a broker connection, not the
worker's task modules.
"""

from celery import Celery

from adapters.queue.names import CELERY_APP_NAME, DEFAULT_QUEUE, TASK_CHAT_COMPACT, TASK_CHAT_RESUME, TASK_CHAT_RUN
from services.chat.contracts import RunId


class CeleryRunQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue(self, run_id: RunId) -> None:
        self._celery.send_task(TASK_CHAT_RUN, args=[str(run_id)], task_id=str(run_id), queue=DEFAULT_QUEUE)

    def enqueue_resume(self, run_id: RunId) -> None:
        """Its own task id: one run may pause and resume several times."""
        self._celery.send_task(TASK_CHAT_RESUME, args=[str(run_id)], queue=DEFAULT_QUEUE)

    def enqueue_compaction(self, run_id: RunId) -> None:
        self._celery.send_task(TASK_CHAT_COMPACT, args=[str(run_id)], queue=DEFAULT_QUEUE)
