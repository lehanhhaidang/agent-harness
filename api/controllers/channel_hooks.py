"""Incoming webhook routes for messaging channel deployments (spec P4-08 part C, P4-12)."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, status

from enums.channels import ChannelName
from extensions.dependencies import ServicesDep
from libs.caller import DeploymentId

router = APIRouter(prefix="/hooks/channels", tags=["channel-hooks"])


@router.post("/telegram/{deployment_id}")
def telegram_webhook(
    deployment_id: UUID,
    body: dict[str, Any],
    services: ServicesDep,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    """Receive one Telegram Bot API update, verify its secret token, and queue handling."""
    accepted = services.channel_chat.accept_webhook(
        ChannelName.TELEGRAM,
        DeploymentId(deployment_id),
        x_telegram_bot_api_secret_token,
        body,
    )
    if not accepted:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid webhook secret")
    return {"ok": True}
