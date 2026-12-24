"""Celery dispatch adapter for inbound channel messages and button clicks."""

from dataclasses import asdict

from celery import Celery

from adapters.queue.names import (
    CELERY_APP_NAME,
    DEFAULT_QUEUE,
    TASK_CHANNEL_DELIVER_POST,
    TASK_CHANNEL_DELIVER_RUN,
    TASK_CHANNEL_HANDLE_BUTTON,
    TASK_CHANNEL_HANDLE_MESSAGE,
)
from libs.caller import DeploymentId
from services.channels.contracts import InboundButtonPress, InboundMessage
from services.chat.contracts import RunId


class CeleryChannelQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery(CELERY_APP_NAME, broker=broker_url)

    def enqueue_message(self, deployment_id: DeploymentId, message: InboundMessage) -> None:
        self._celery.send_task(
            TASK_CHANNEL_HANDLE_MESSAGE, args=[str(deployment_id), asdict(message)], queue=DEFAULT_QUEUE
        )

    def enqueue_button(self, deployment_id: DeploymentId, press: InboundButtonPress) -> None:
        self._celery.send_task(
            TASK_CHANNEL_HANDLE_BUTTON, args=[str(deployment_id), asdict(press)], queue=DEFAULT_QUEUE
        )

    def enqueue_deliver_run(self, run_id: RunId) -> None:
        self._celery.send_task(TASK_CHANNEL_DELIVER_RUN, args=[str(run_id)], queue=DEFAULT_QUEUE)

    def enqueue_deliver_post(self, message_id: RunId) -> None:
        self._celery.send_task(TASK_CHANNEL_DELIVER_POST, args=[str(message_id)], queue=DEFAULT_QUEUE)
