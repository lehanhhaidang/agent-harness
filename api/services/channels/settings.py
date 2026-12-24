"""Channel deployment settings serialization and shared channel-deployment ports (specs P4-08, P4-12)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from enums.channels import (
    ChannelAccessMode,
    ChannelConnectionState,
    ChannelReceiveMode,
    DiscordReplyScope,
)
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from services.channels.contracts import (
    AllowedChannelUser,
    ChannelDeploymentSettings,
    ChatInfo,
    ConnectionId,
)


@dataclass(frozen=True, slots=True)
class ChannelDeploymentTarget:
    """Everything the webhook, runner, or chat worker needs to serve one `channel` deployment."""

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    connection_id: ConnectionId
    channel: str
    name: str
    enabled: bool
    history_enabled: bool
    settings: ChannelDeploymentSettings


def channel_settings_from_dict(
    data: Mapping[str, Any] | None, *, default_mode: ChannelReceiveMode
) -> ChannelDeploymentSettings:
    raw = data or {}
    mode_raw = raw.get("receive_mode")
    try:
        receive_mode = ChannelReceiveMode(str(mode_raw)) if mode_raw else default_mode
    except ValueError:
        receive_mode = default_mode
    access_raw = raw.get("access_mode")
    try:
        access_mode = ChannelAccessMode(str(access_raw)) if access_raw else ChannelAccessMode.ANYONE
    except ValueError:
        access_mode = ChannelAccessMode.ANYONE
    scope_raw = raw.get("discord_scope")
    try:
        discord_scope = DiscordReplyScope(str(scope_raw)) if scope_raw else DiscordReplyScope.DM_AND_MENTIONS
    except ValueError:
        discord_scope = DiscordReplyScope.DM_AND_MENTIONS
    state_raw = raw.get("connection_state")
    try:
        conn_state = ChannelConnectionState(str(state_raw)) if state_raw else ChannelConnectionState.DISCONNECTED
    except ValueError:
        conn_state = ChannelConnectionState.DISCONNECTED
    allowed: list[AllowedChannelUser] = []
    for item in raw.get("allowed_users") or ():
        if isinstance(item, Mapping) and item.get("id"):
            allowed.append(
                AllowedChannelUser(
                    id=str(item["id"]),
                    name=str(item.get("name") or ""),
                    username=str(item["username"]) if item.get("username") else None,
                )
            )
    welcome = raw.get("welcome_message")
    conn_error = raw.get("connection_error")
    secret = raw.get("webhook_secret")
    return ChannelDeploymentSettings(
        receive_mode=receive_mode,
        access_mode=access_mode,
        allowed_users=tuple(allowed),
        welcome_message=welcome if isinstance(welcome, str) and welcome.strip() else None,
        discord_scope=discord_scope,
        mention_everyone=raw.get("mention_everyone") is True,
        show_sources=raw.get("show_sources") is True,
        connection_state=conn_state,
        connection_error=conn_error if isinstance(conn_error, str) and conn_error else None,
        webhook_secret=secret if isinstance(secret, str) and secret else None,
    )


def channel_settings_to_dict(settings: ChannelDeploymentSettings) -> dict[str, Any]:
    return {
        "receive_mode": settings.receive_mode.value,
        "access_mode": settings.access_mode.value,
        "allowed_users": [{"id": u.id, "name": u.name, "username": u.username} for u in settings.allowed_users],
        "welcome_message": settings.welcome_message,
        "discord_scope": settings.discord_scope.value,
        "mention_everyone": settings.mention_everyone,
        "show_sources": settings.show_sources,
        "connection_state": settings.connection_state.value,
        "connection_error": settings.connection_error,
        "webhook_secret": settings.webhook_secret,
    }


def default_receive_mode(channel: str, *, https_public_url: bool) -> ChannelReceiveMode:
    if channel == "discord":
        return ChannelReceiveMode.GATEWAY
    return ChannelReceiveMode.WEBHOOK if https_public_url else ChannelReceiveMode.POLLING


class ChannelSeenChatStore(Protocol):
    """Persists chats that wrote to a deployed bot so Recent chats and Add people stay populated."""

    def record(self, workspace_id: WorkspaceId, connection_id: ConnectionId, chat: ChatInfo, now: datetime) -> None: ...

    def list(self, workspace_id: WorkspaceId, connection_id: ConnectionId, *, limit: int = 50) -> list[ChatInfo]: ...


@dataclass(frozen=True, slots=True)
class PostedMessage:
    """A message the agent added to a channel conversation without being asked (spec W10-03b)."""

    deployment_id: DeploymentId
    scope: str
    """Where the conversation is, such as `private:42`."""
    subject: str
    """Whose it is, such as `telegram:42`."""
    text: str


def may_write(target: "ChannelDeploymentTarget", sender_id: str) -> bool:
    """Whether the bot serves this person of its chat app."""
    if target.settings.access_mode is ChannelAccessMode.ANYONE:
        return True
    return any(user.id == sender_id for user in target.settings.allowed_users)


class ChannelDeploymentStore(Protocol):
    """Queries and updates `channel` deployments for inbound routing and the background runner."""

    def get_target(self, deployment_id: DeploymentId) -> ChannelDeploymentTarget | None: ...

    def find_by_connection(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId
    ) -> ChannelDeploymentTarget | None: ...

    def posted(self, message_id: UUID) -> PostedMessage | None:
        """None when it is gone or not in a channel conversation."""
        ...

    def list_active_runner_targets(self) -> list[ChannelDeploymentTarget]:
        """Every enabled `channel` deployment receiving via `polling` or `gateway`, across all workspaces."""
        ...

    def set_connection_state(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        state: ChannelConnectionState,
        error: str | None = None,
    ) -> None: ...

    def upsert_channel_end_user(
        self, workspace_id: WorkspaceId, app_id: AppId, deployment_id: DeploymentId, subject: str
    ) -> EndUserId: ...
