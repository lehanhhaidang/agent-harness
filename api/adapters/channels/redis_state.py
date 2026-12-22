"""Redis-backed state and reload pub/sub for channel deployments (specs P4-08 C, P4-12)."""

import json
from typing import Any
from uuid import UUID

from redis import Redis

from adapters.redis_keys import (
    CHANNEL_BUTTON_PREFIX,
    CHANNEL_DELIVERY_PREFIX,
    CHANNEL_NEW_CONV_PREFIX,
    CHANNEL_SEEN_PREFIX,
    CHANNELS_RELOAD_CHANNEL,
    redis_key,
)
from enums.approvals import InputAction
from libs.caller import DeploymentId, WorkspaceId
from services.approvals.contracts import ApprovalId
from services.channels.chat import ButtonActionData, PendingChannelDelivery
from services.channels.contracts import ChannelButton, ConnectionId
from services.chat.contracts import RunId

NEW_CONV_TTL_SECONDS = 24 * 60 * 60


class RedisChannelState:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def mark_seen_update(self, deployment_id: DeploymentId, update_id: str, *, ttl_seconds: int) -> bool:
        key = redis_key(CHANNEL_SEEN_PREFIX, deployment_id, update_id)
        return bool(self._redis.set(key, "1", nx=True, ex=ttl_seconds))

    def store_button_action(self, token: str, data: ButtonActionData, *, ttl_seconds: int) -> None:
        payload = {
            "deployment_id": str(data.deployment_id),
            "run_id": str(data.run_id),
            "request_id": str(data.request_id),
            "expected_sender_id": data.expected_sender_id,
            "action": data.action.value,
            "option_id": data.option_id,
            "prompt_text": data.prompt_text,
            "buttons": [{"id": b.id, "label": b.label} for b in data.buttons],
        }
        self._redis.set(redis_key(CHANNEL_BUTTON_PREFIX, token), json.dumps(payload), ex=ttl_seconds)

    def get_button_action(self, token: str) -> ButtonActionData | None:
        raw = self._redis.get(redis_key(CHANNEL_BUTTON_PREFIX, token))
        if not raw:
            return None
        data = json.loads(str(raw))
        return ButtonActionData(
            deployment_id=DeploymentId(UUID(data["deployment_id"])),
            run_id=RunId(UUID(data["run_id"])),
            request_id=ApprovalId(UUID(data["request_id"])),
            expected_sender_id=str(data["expected_sender_id"]),
            action=InputAction(data["action"]),
            option_id=data.get("option_id"),
            prompt_text=str(data.get("prompt_text") or ""),
            buttons=tuple(ChannelButton(id=str(b["id"]), label=str(b["label"])) for b in data.get("buttons", [])),
        )

    def store_pending_delivery(self, run_id: RunId, data: PendingChannelDelivery, *, ttl_seconds: int) -> None:
        payload = {
            "workspace_id": str(data.workspace_id),
            "deployment_id": str(data.deployment_id),
            "connection_id": str(data.connection_id),
            "chat_id": data.chat_id,
            "sender_id": data.sender_id,
            "sender_name": data.sender_name,
            "sender_username": data.sender_username,
            "read_from": data.read_from,
        }
        self._redis.set(redis_key(CHANNEL_DELIVERY_PREFIX, run_id), json.dumps(payload), ex=ttl_seconds)

    def get_pending_delivery(self, run_id: RunId) -> PendingChannelDelivery | None:
        return _pending(self._redis.get(redis_key(CHANNEL_DELIVERY_PREFIX, run_id)))

    def claim_delivery(self, run_id: RunId, read_from: str, *, ttl_seconds: int) -> bool:
        key = redis_key(CHANNEL_DELIVERY_PREFIX, run_id, read_from)
        return bool(self._redis.set(key, "1", nx=True, ex=ttl_seconds))

    def pop_pending_delivery(self, run_id: RunId) -> PendingChannelDelivery | None:
        return _pending(self._redis.getdel(redis_key(CHANNEL_DELIVERY_PREFIX, run_id)))

    def mark_new_conversation(self, deployment_id: DeploymentId, sender_id: str, scope: str) -> None:
        self._redis.set(
            redis_key(CHANNEL_NEW_CONV_PREFIX, deployment_id, sender_id, scope), "1", ex=NEW_CONV_TTL_SECONDS
        )

    def consume_new_conversation(self, deployment_id: DeploymentId, sender_id: str, scope: str) -> bool:
        return bool(self._redis.delete(redis_key(CHANNEL_NEW_CONV_PREFIX, deployment_id, sender_id, scope)))

    def notify_reload(self) -> None:
        self._redis.publish(CHANNELS_RELOAD_CHANNEL, "1")


def _pending(raw: Any) -> PendingChannelDelivery | None:
    if not raw:
        return None
    data = json.loads(str(raw))
    return PendingChannelDelivery(
        workspace_id=WorkspaceId(UUID(data["workspace_id"])),
        deployment_id=DeploymentId(UUID(data["deployment_id"])),
        connection_id=ConnectionId(UUID(data["connection_id"])),
        chat_id=str(data["chat_id"]),
        sender_id=str(data["sender_id"]),
        sender_name=str(data["sender_name"]),
        sender_username=data.get("sender_username"),
        read_from=str(data["read_from"]),
    )
