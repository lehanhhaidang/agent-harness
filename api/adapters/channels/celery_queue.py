"""Celery dispatch adapter for inbound channel messages and button clicks."""

from dataclasses import asdict

from celery import Celery

from libs.caller import DeploymentId
from services.channels.contracts import InboundButtonPress, InboundMessage
from services.chat.contracts import RunId

CHANNEL_QUEUE = "default"


class CeleryChannelQueue:
    def __init__(self, broker_url: str) -> None:
        self._celery = Celery("harness-api", broker=broker_url)

    def enqueue_message(self, deployment_id: DeploymentId, message: InboundMessage) -> None:
        self._celery.send_task(
            "channels.handle_message", args=[str(deployment_id), asdict(message)], queue=CHANNEL_QUEUE
        )

    def enqueue_button(self, deployment_id: DeploymentId, press: InboundButtonPress) -> None:
        self._celery.send_task("channels.handle_button", args=[str(deployment_id), asdict(press)], queue=CHANNEL_QUEUE)

    def enqueue_deliver_run(self, run_id: RunId) -> None:
        self._celery.send_task("channels.deliver_run", args=[str(run_id)], queue=CHANNEL_QUEUE)
