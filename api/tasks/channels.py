"""Celery tasks for inbound channel messages, button clicks, and resumed channel runs (specs P4-08 C, P4-12)."""

from typing import Any
from uuid import UUID

from celery import shared_task

from adapters.queue.names import (
    TASK_CHANNEL_DELIVER_POST,
    TASK_CHANNEL_DELIVER_RUN,
    TASK_CHANNEL_HANDLE_BUTTON,
    TASK_CHANNEL_HANDLE_MESSAGE,
)
from extensions.celery_setup import task_services
from libs.caller import DeploymentId
from services.channels.contracts import InboundButtonPress, InboundMessage
from services.chat.contracts import RunId
from tasks.base import DawkeepTask


@shared_task(base=DawkeepTask, name=TASK_CHANNEL_HANDLE_MESSAGE)
def handle_channel_message(deployment_id: str, payload: dict[str, Any]) -> None:
    message = InboundMessage(
        update_id=str(payload["update_id"]),
        chat_id=str(payload["chat_id"]),
        chat_kind=payload["chat_kind"],
        chat_title=str(payload["chat_title"]),
        sender_id=str(payload["sender_id"]),
        sender_name=str(payload["sender_name"]),
        sender_username=payload.get("sender_username"),
        text=payload.get("text"),
        is_mention=bool(payload.get("is_mention", False)),
    )
    task_services().channel_chat.handle_message(DeploymentId(UUID(deployment_id)), message)


@shared_task(base=DawkeepTask, name=TASK_CHANNEL_HANDLE_BUTTON)
def handle_channel_button(deployment_id: str, payload: dict[str, Any]) -> None:
    press = InboundButtonPress(
        update_id=str(payload["update_id"]),
        chat_id=str(payload["chat_id"]),
        message_id=str(payload["message_id"]),
        sender_id=str(payload["sender_id"]),
        sender_name=str(payload["sender_name"]),
        sender_username=payload.get("sender_username"),
        callback_data=str(payload["callback_data"]),
        callback_id=payload.get("callback_id"),
        chat_kind=payload.get("chat_kind", "private"),
    )
    task_services().channel_chat.handle_button(DeploymentId(UUID(deployment_id)), press)


@shared_task(base=DawkeepTask, name=TASK_CHANNEL_DELIVER_RUN)
def deliver_channel_run(run_id: str) -> None:
    task_services().channel_chat.deliver(RunId(UUID(run_id)))


@shared_task(base=DawkeepTask, name=TASK_CHANNEL_DELIVER_POST)
def deliver_channel_post(message_id: str) -> None:
    task_services().channel_chat.deliver_post(RunId(UUID(message_id)))
