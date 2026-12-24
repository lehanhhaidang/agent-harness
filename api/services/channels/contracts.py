"""Records, ports, and errors of the channels slice (spec P4-08, part A).

A channel plugin is described by a manifest and implements `ChannelPlugin`. Like model plugins, it never reads
settings or the database: it receives validated, decrypted credentials.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NewType, Protocol
from uuid import UUID

from enums.channels import (
    ChannelAccessMode,
    ChannelConnectionState,
    ChannelErrorKind,
    ChannelReceiveMode,
    ConnectionStatus,
    DiscordReplyScope,
)
from libs.caller import WorkspaceId
from services.providers.contracts import CredentialValues, FormField

ConnectionId = NewType("ConnectionId", UUID)
BUTTON_CALLBACK_PREFIX = "req:"
"""Prefix on Telegram `callback_data` and Discord `custom_id` values owned by interactive button prompts."""

QUESTION_CALLBACK_PREFIX = "wq:"
"""The same for a button that answers a question of a workflow (spec W10-11)."""
MENU_CALLBACK_PREFIX = "wf:"
"""The same for a button that starts the workflow of the bot."""

PRESSED_VALUE = "button.value"
PRESSED_ON = "button.message_id"
"""Run variables of a message that was written by pressing a button: its value, and for a button that answers a
question, the message it was on."""

# ---------- manifests and checks ----------


@dataclass(frozen=True, slots=True)
class ChannelPluginManifest:
    name: str
    label: str
    description: str
    credential_schema: tuple[FormField, ...]
    max_message_length: int
    """Longer texts are split before sending."""
    buttons: bool
    """Whether a message can carry answer buttons."""
    max_caption_length: int = 1024
    """The longest text a message with a file can carry."""
    receive_modes: tuple[ChannelReceiveMode, ...] = ()
    """How deployments on this channel receive incoming messages."""


@dataclass(frozen=True, slots=True)
class ChannelButton:
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class LinkButton:
    """A button that opens an address."""

    label: str
    url: str


@dataclass(frozen=True, slots=True)
class ValueButton:
    """A button whose press comes back to the bot."""

    label: str
    data: str
    """Starts with one of the prefixes above; at most 64 bytes."""


@dataclass(frozen=True, slots=True)
class MessageEdit:
    chat: str
    message_id: str
    text: str
    buttons: tuple[ChannelButton, ...] = ()
    chosen_id: str | None = None


@dataclass(frozen=True, slots=True)
class InboundMessage:
    """One normalized message sent by a user on a messaging platform (specs P4-08, P4-12)."""

    update_id: str
    chat_id: str
    chat_kind: Literal["private", "group", "channel"]
    chat_title: str
    sender_id: str
    sender_name: str
    sender_username: str | None = None
    text: str | None = None
    """None when the message contained only media (photo, voice, file) with no text."""
    is_mention: bool = False
    """True when the bot was explicitly mentioned in a guild/group channel."""


@dataclass(frozen=True, slots=True)
class InboundButtonPress:
    """One normalized click on a button of the bot."""

    update_id: str
    chat_id: str
    message_id: str
    sender_id: str
    sender_name: str
    callback_data: str
    sender_username: str | None = None
    callback_id: str | None = None
    chat_kind: Literal["private", "group", "channel"] = "private"


@dataclass(frozen=True, slots=True)
class AllowedChannelUser:
    id: str
    name: str = ""
    username: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelDeploymentSettings:
    """Settings of a `channel` deployment (specs P4-08 part C, P4-12)."""

    receive_mode: ChannelReceiveMode
    access_mode: ChannelAccessMode = ChannelAccessMode.ANYONE
    allowed_users: tuple[AllowedChannelUser, ...] = ()
    welcome_message: str | None = None
    discord_scope: DiscordReplyScope = DiscordReplyScope.DM_AND_MENTIONS
    mention_everyone: bool = False
    """Discord: whether an answer may notify `@everyone`, `@here`, and roles."""
    show_sources: bool = False
    """Whether an answer keeps its `[1]` markers and ends with the documents they stand for."""
    connection_state: ChannelConnectionState = ChannelConnectionState.DISCONNECTED
    connection_error: str | None = None
    webhook_secret: str | None = None
    """Telegram webhook secret token; never returned to Admin UI clients."""


@dataclass(frozen=True, slots=True)
class ChannelAccount:
    """Who the credentials belong to on the platform: for Telegram, the bot."""

    id: str
    """The platform's stable id; one account can be connected once per installation."""
    name: str
    username: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelCheck:
    ok: bool
    account: ChannelAccount | None = None
    """Set when `ok`."""
    error_kind: ChannelErrorKind | None = None
    message: str | None = None
    """Safe to show to the admin; never contains the credentials."""


@dataclass(frozen=True, slots=True)
class OutgoingFile:
    name: str
    data: bytes
    as_photo: bool = False
    """Shown as a picture instead of a file, where the platform tells them apart."""


@dataclass(frozen=True, slots=True)
class OutgoingMessage:
    """One message ready to send: plain text plus the platform's formatting, already within its length limit."""

    text: str
    formatting: tuple[Mapping[str, Any], ...] = ()
    """For Telegram, `MessageEntity` objects as JSON."""
    file: OutgoingFile | None = None
    """A file in the message; `text` is then its caption, or empty."""
    mention_everyone: bool = False
    """Whether `@everyone`, `@here`, and role mentions in `text` notify people, where the platform has them."""
    silent: bool = False
    """Delivered without a sound."""
    buttons: tuple[tuple[LinkButton | ValueButton, ...], ...] = ()
    """Rows of buttons under the message."""


@dataclass(frozen=True, slots=True)
class ChatInfo:
    """A chat the account has seen, offered when choosing where to send."""

    id: str
    title: str
    kind: Literal["private", "group", "channel"]
    username: str | None = None


class ChannelSendError(Exception):
    """A send the platform did not accept. `message` is safe to show to the admin and never holds credentials."""

    def __init__(
        self,
        kind: Literal["temporary", "refused", "credentials", "unknown"],
        message: str,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        """`temporary` may succeed later; `refused` will not (blocked, no such chat); `credentials` were revoked;
        `unknown`: the request went out but no answer came, so it may have been delivered."""
        self.message = message
        self.retry_after_seconds = retry_after_seconds


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ConnectionRecord:
    id: ConnectionId
    channel: str
    name: str
    account: ChannelAccount
    status: ConnectionStatus
    last_error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ConnectionUsage:
    """A deployment that receives through the connection, or a workflow that sends through it."""

    kind: Literal["deployment", "workflow"]
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class ConnectionView:
    record: ConnectionRecord
    credentials: Mapping[str, str]
    """Secret fields masked; send a masked value back to keep it."""
    used_by: tuple[ConnectionUsage, ...]


@dataclass(frozen=True, slots=True)
class NewConnection:
    id: ConnectionId
    channel: str
    name: str
    account: ChannelAccount
    encrypted_credentials: str


@dataclass(frozen=True, slots=True)
class ConnectionChange:
    """None leaves a value as it is."""

    name: str | None = None
    account: ChannelAccount | None = None
    encrypted_credentials: str | None = None
    status: ConnectionStatus | None = None
    last_error: str | None = None
    """Written together with `status`."""


# ---------- errors ----------


class ChannelsError(Exception):
    """Base error of the channels slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class UnknownChannelError(ChannelsError):
    message = "This channel is not installed."


class ConnectionNotFoundError(ChannelsError):
    message = "This connection does not exist."


class InvalidConnectionError(ChannelsError):
    message = "Give the connection a name of 1 to 100 characters."


class ConnectionNameTakenError(ChannelsError):
    message = "A connection with this name already exists."


class ConnectionCredentialsInvalidError(ChannelsError):
    message = "The platform does not accept these credentials."


class ChannelUnreachableError(ChannelsError):
    message = "The platform could not be reached. Try again in a moment."


class ConnectionExistsError(ChannelsError):
    message = "This bot is already connected, in this workspace or another one."


class ConnectionInUseError(ChannelsError):
    def __init__(self, used_by: tuple[ConnectionUsage, ...]) -> None:
        names = ", ".join(u.name for u in used_by)
        super().__init__(f"This connection is in use by {names}. Stop using it there first.")
        self.used_by = used_by


class ChannelRefusedError(ChannelsError):
    message = "The platform refused the request."


class ConnectionLimitReachedError(ChannelsError):
    message = "This workspace has reached the maximum number of connections."


# ---------- ports ----------


class ChannelPlugin(Protocol):
    @property
    def manifest(self) -> ChannelPluginManifest: ...

    def check(self, credentials: CredentialValues) -> ChannelCheck:
        """Ask the platform who these credentials belong to. Never raises for platform failures."""
        ...

    def prepare(self, text: str, *, markdown: bool) -> list[OutgoingMessage]:
        """`text` as messages within the length limit: Markdown converted to the platform's formatting, or plain."""
        ...

    def send(self, credentials: CredentialValues, chat: str, message: OutgoingMessage) -> str:
        """Send one message; returns the platform's message id. Raises `ChannelSendError`."""
        ...

    def replace_text(self, credentials: CredentialValues, chat: str, message_id: str, message: OutgoingMessage) -> None:
        """Replace the text (or the caption), formatting, and buttons of a message the account sent. Safe to repeat,
        so no answer in time is `temporary`. Raises `ChannelSendError`."""
        ...

    def recent_chats(self, credentials: CredentialValues) -> list[ChatInfo]:
        """Chats the account has seen lately. Raises `ChannelSendError` (`refused` when the platform cannot list
        them, such as a Telegram bot receiving through a webhook)."""
        ...

    def send_buttons(
        self, credentials: CredentialValues, chat: str, message: OutgoingMessage, buttons: Sequence[ChannelButton]
    ) -> str:
        """Send one message with interactive answer buttons; returns the platform's message id."""
        ...

    def edit_message(self, credentials: CredentialValues, edit: MessageEdit) -> None:
        """Update a sent message (for locking buttons and marking the chosen answer). Best-effort."""
        ...

    def send_typing(self, credentials: CredentialValues, chat: str) -> None:
        """Show a typing indicator while the agent works. Best-effort; never raises."""
        ...

    def connect_webhook(self, credentials: CredentialValues, url: str, secret_token: str) -> None:
        """Register an incoming webhook route on the platform. Raises `ChannelSendError`."""
        ...

    def disconnect_webhook(self, credentials: CredentialValues) -> None:
        """Remove an incoming webhook route on the platform. Raises `ChannelSendError`."""
        ...

    def poll_updates(self, credentials: CredentialValues, *, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        """Fetch incoming updates via long polling (Telegram). Raises `ChannelSendError`."""
        ...

    def answer_callback(self, credentials: CredentialValues, callback_id: str, text: str | None = None) -> None:
        """Close a button click spinner on platforms that require it (Telegram). Best-effort."""
        ...

    def parse_update(self, update: Mapping[str, Any]) -> InboundMessage | InboundButtonPress | None:
        """Normalize one raw webhook/polling update into a message or button press, or None if ignored."""
        ...


class ChannelCatalog(Protocol):
    def all(self) -> list[ChannelPlugin]: ...

    def get(self, name: str) -> ChannelPlugin:
        """Raises `UnknownChannelError`."""
        ...


class ConnectionStore(Protocol):
    """Every operation is scoped by `workspace_id`; ids of another workspace behave as missing."""

    def list(self, workspace_id: WorkspaceId) -> list[ConnectionRecord]: ...

    def get(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> ConnectionRecord:
        """Raises `ConnectionNotFoundError`."""
        ...

    def encrypted_credentials(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> str:
        """Raises `ConnectionNotFoundError`."""
        ...

    def create(
        self, workspace_id: WorkspaceId, connection: NewConnection, *, max_per_workspace: int
    ) -> ConnectionRecord:
        """Raises `ConnectionNameTakenError`, `ConnectionExistsError` (the account is connected anywhere in the
        installation), or `ConnectionLimitReachedError`."""
        ...

    def update(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, change: ConnectionChange
    ) -> ConnectionRecord:
        """Raises `ConnectionNotFoundError`, `ConnectionNameTakenError`, or `ConnectionExistsError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> None: ...


class ConnectionUsages(Protocol):
    def of(self, workspace_id: WorkspaceId) -> Mapping[ConnectionId, tuple[ConnectionUsage, ...]]:
        """What uses each connection of the workspace; connections in use by nothing may be left out."""
        ...
