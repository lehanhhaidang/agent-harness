"""Queue chat runs for Celery workers.

The API only sends tasks by name, so it needs a broker connection, not the
worker's task modules.
"""

from celery import Celery

from services.chat.contracts import RunId

CHAT_RUN_TASK = "chat.run"
CHAT_QUEUE = "default"


class CeleryRunQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery("harness-api", broker=broker_url)

    def enqueue(self, run_id: RunId) -> None:
        self._celery.send_task(CHAT_RUN_TASK, args=[str(run_id)], task_id=str(run_id), queue=CHAT_QUEUE)
