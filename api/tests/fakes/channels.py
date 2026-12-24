"""In-memory fakes of the channels ports."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from enums.channels import ChannelErrorKind, ChannelReceiveMode, ConnectionStatus
from enums.providers import FieldType
from libs.caller import WorkspaceId
from services.channels.contracts import (
    ChannelAccount,
    ChannelButton,
    ChannelCheck,
    ChannelPlugin,
    ChannelPluginManifest,
    ChannelSendError,
    ChatInfo,
    ConnectionChange,
    ConnectionExistsError,
    ConnectionId,
    ConnectionLimitReachedError,
    ConnectionNameTakenError,
    ConnectionNotFoundError,
    ConnectionRecord,
    ConnectionUsage,
    InboundButtonPress,
    InboundMessage,
    MessageEdit,
    NewConnection,
    OutgoingMessage,
    UnknownChannelError,
)
from services.providers.contracts import CredentialValues, FormField
from tests.fakes.accounts import FIXED_NOW

FAKE_CHANNEL = ChannelPluginManifest(
    name="fakechat",
    label="Fake chat",
    description="Test channel",
    credential_schema=(FormField(name="token", label="Token", type=FieldType.SECRET, required=True),),
    max_message_length=100,
    buttons=True,
    receive_modes=(ChannelReceiveMode.WEBHOOK, ChannelReceiveMode.POLLING),
)


@dataclass
class FakeChannelPlugin:
    """Accepts tokens `good-<bot>-<padding>`; `down` means the platform is unreachable."""

    checked: list[dict[str, str]] = field(default_factory=list)

    @property
    def manifest(self) -> ChannelPluginManifest:
        return FAKE_CHANNEL

    def check(self, credentials: CredentialValues) -> ChannelCheck:
        token = credentials.get("token", "")
        self.checked.append(dict(credentials))
        if token == "down":
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message="unreachable")
        if not token.startswith("good-"):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message="refused")
        bot = token.split("-")[1]
        return ChannelCheck(ok=True, account=ChannelAccount(id=bot, name=bot.title(), username=f"{bot}_bot"))

    sent: list[tuple[str, str]] = field(default_factory=list)
    messages: list[OutgoingMessage] = field(default_factory=list)
    replaced: list[tuple[str, str, str]] = field(default_factory=list)
    everyone: list[bool] = field(default_factory=list)
    """Whether each sent message may notify everyone."""
    files: list[tuple[str, bytes]] = field(default_factory=list)
    failures: list[ChannelSendError] = field(default_factory=list)
    """Raised by the next sends, in order, before they succeed."""

    def prepare(self, text: str, *, markdown: bool) -> list[OutgoingMessage]:
        """Parts of at most `max_message_length` characters; Markdown keeps a marker so tests can tell."""
        size = FAKE_CHANNEL.max_message_length
        body = f"md:{text}" if markdown else text
        return [OutgoingMessage(text=body[i : i + size]) for i in range(0, len(body), size)]

    def send(self, credentials: CredentialValues, chat: str, message: OutgoingMessage) -> str:
        if self.failures:
            raise self.failures.pop(0)
        if message.file is not None:
            self.files.append((message.file.name, message.file.data))
        self.sent.append((chat, message.text))
        self.messages.append(message)
        self.everyone.append(message.mention_everyone)
        return str(len(self.sent))

    def replace_text(self, credentials: CredentialValues, chat: str, message_id: str, message: OutgoingMessage) -> None:
        if self.failures:
            raise self.failures.pop(0)
        self.replaced.append((chat, message_id, message.text))

    def recent_chats(self, credentials: CredentialValues) -> list[ChatInfo]:
        return [ChatInfo(id="42", title="Dang", kind="private", username="dang")]

    buttons_sent: list[tuple[str, str, list[ChannelButton]]] = field(default_factory=list)
    edits: list[tuple[str, str, str, str | None]] = field(default_factory=list)
    typings: list[str] = field(default_factory=list)
    webhooks: list[tuple[str, str]] = field(default_factory=list)
    disconnected: int = 0
    callbacks: list[tuple[str, str | None]] = field(default_factory=list)

    def send_buttons(
        self, credentials: CredentialValues, chat: str, message: OutgoingMessage, buttons: Sequence[ChannelButton]
    ) -> str:
        self.buttons_sent.append((chat, message.text, list(buttons)))
        return f"btn-{len(self.buttons_sent)}"

    def edit_message(self, credentials: CredentialValues, edit: MessageEdit) -> None:
        del credentials
        self.edits.append((edit.chat, edit.message_id, edit.text, edit.chosen_id))

    def send_typing(self, credentials: CredentialValues, chat: str) -> None:
        del credentials
        self.typings.append(chat)

    def connect_webhook(self, credentials: CredentialValues, url: str, secret_token: str) -> None:
        del credentials
        self.webhooks.append((url, secret_token))

    def disconnect_webhook(self, credentials: CredentialValues) -> None:
        del credentials
        self.disconnected += 1

    def poll_updates(self, credentials: CredentialValues, *, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        del credentials, offset, timeout
        return []

    def answer_callback(self, credentials: CredentialValues, callback_id: str, text: str | None = None) -> None:
        del credentials
        self.callbacks.append((callback_id, text))

    def parse_update(self, update: Mapping[str, Any]) -> InboundMessage | InboundButtonPress | None:
        del update
        return None


@dataclass
class FakeChannelCatalog:
    plugin: ChannelPlugin

    def all(self) -> list[ChannelPlugin]:
        return [self.plugin]

    def get(self, name: str) -> ChannelPlugin:
        if name != self.plugin.manifest.name:
            raise UnknownChannelError
        return self.plugin


@dataclass
class InMemoryConnections:
    rows: dict[ConnectionId, tuple[WorkspaceId, ConnectionRecord, str]] = field(default_factory=dict)

    def list(self, workspace_id: WorkspaceId) -> list[ConnectionRecord]:
        return [record for ws, record, _ in self.rows.values() if ws == workspace_id]

    def get(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> ConnectionRecord:
        return self._row(workspace_id, connection_id)[1]

    def encrypted_credentials(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> str:
        return self._row(workspace_id, connection_id)[2]

    def create(
        self, workspace_id: WorkspaceId, connection: NewConnection, *, max_per_workspace: int
    ) -> ConnectionRecord:
        if len(self.list(workspace_id)) >= max_per_workspace:
            raise ConnectionLimitReachedError
        self._unique(workspace_id, connection.id, connection.channel, connection.name, connection.account.id)
        record = ConnectionRecord(
            id=connection.id,
            channel=connection.channel,
            name=connection.name,
            account=connection.account,
            status=ConnectionStatus.WORKING,
            last_error=None,
            created_at=FIXED_NOW,
            updated_at=FIXED_NOW,
        )
        self.rows[connection.id] = (workspace_id, record, connection.encrypted_credentials)
        return record

    def update(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, change: ConnectionChange
    ) -> ConnectionRecord:
        _, record, encrypted = self._row(workspace_id, connection_id)
        name = change.name or record.name
        account = change.account or record.account
        self._unique(workspace_id, connection_id, record.channel, name, account.id)
        record = replace(record, name=name, account=account)
        if change.status is not None:
            record = replace(record, status=change.status, last_error=change.last_error)
        self.rows[connection_id] = (workspace_id, record, change.encrypted_credentials or encrypted)
        return record

    def delete(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> None:
        if connection_id in self.rows and self.rows[connection_id][0] == workspace_id:
            del self.rows[connection_id]

    def _row(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> tuple[WorkspaceId, ConnectionRecord, str]:
        row = self.rows.get(connection_id)
        if row is None or row[0] != workspace_id:
            raise ConnectionNotFoundError
        return row

    def _unique(self, ws: WorkspaceId, own: ConnectionId, channel: str, name: str, account_id: str) -> None:
        for other_ws, other, _ in self.rows.values():
            if other.id == own:
                continue
            if other.channel == channel and other.account.id == account_id:
                raise ConnectionExistsError
            if other_ws == ws and other.name == name:
                raise ConnectionNameTakenError


@dataclass
class FixedUsages:
    used: dict[ConnectionId, tuple[ConnectionUsage, ...]] = field(default_factory=dict)

    def of(self, workspace_id: WorkspaceId) -> dict[ConnectionId, tuple[ConnectionUsage, ...]]:
        return self.used
