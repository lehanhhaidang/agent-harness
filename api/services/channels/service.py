"""Connection use cases: add, rename, replace credentials, check, and delete (spec P4-08, part A)."""

import json
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass

from enums.channels import ChannelErrorKind, ConnectionStatus
from libs.caller import AdminCaller, WorkspaceId
from services.channels.composing import Extras, compose
from services.channels.contracts import (
    ChannelCatalog,
    ChannelCheck,
    ChannelPlugin,
    ChannelPluginManifest,
    ChannelRefusedError,
    ChannelSendError,
    ChannelUnreachableError,
    ChatInfo,
    ConnectionChange,
    ConnectionCredentialsInvalidError,
    ConnectionId,
    ConnectionInUseError,
    ConnectionRecord,
    ConnectionStore,
    ConnectionUsages,
    ConnectionView,
    InvalidConnectionError,
    NewConnection,
    OutgoingMessage,
)
from services.channels.settings import ChannelSeenChatStore
from services.providers.contracts import CredentialCipher, CredentialValues
from services.providers.credentials import mask_values, merge_and_validate

MAX_NAME_LENGTH = 100
DEFAULT_MAX_PER_WORKSPACE = 20


@dataclass(frozen=True, slots=True)
class ConnectionService:
    """Every admin (owner or admin) may manage connections.

    Invariants:
    - Credentials are stored encrypted, bound to their workspace and connection, and never returned unmasked.
    - A connection is only saved with credentials the platform accepted, so its account is known.
    """

    catalog: ChannelCatalog
    store: ConnectionStore
    cipher: CredentialCipher
    usages: ConnectionUsages
    new_id: Callable[[], ConnectionId]
    max_per_workspace: Callable[[], int] = lambda: DEFAULT_MAX_PER_WORKSPACE
    seen_chats: ChannelSeenChatStore | None = None
    on_credentials_changed: Callable[[WorkspaceId, ConnectionId], None] | None = None

    def channels(self) -> list[ChannelPluginManifest]:
        return [plugin.manifest for plugin in self.catalog.all()]

    def all(self, caller: AdminCaller) -> list[ConnectionView]:
        used = self.usages.of(caller.workspace_id)
        return [self._view(caller.workspace_id, r, used.get(r.id, ())) for r in self.store.list(caller.workspace_id)]

    def get(self, caller: AdminCaller, connection_id: ConnectionId) -> ConnectionView:
        record = self.store.get(caller.workspace_id, connection_id)
        return self._view(caller.workspace_id, record, self.usages.of(caller.workspace_id).get(record.id, ()))

    def create(self, caller: AdminCaller, channel: str, name: str, submitted: Mapping[str, str]) -> ConnectionView:
        """Check the credentials with the platform, then store them.

        Raises `UnknownChannelError`, `InvalidConnectionError`, `InvalidCredentialsInputError`,
        `ConnectionCredentialsInvalidError`, `ChannelUnreachableError`, or the store's errors.
        """
        plugin = self.catalog.get(channel)
        clean = _name(name)
        values = merge_and_validate(plugin.manifest.credential_schema, submitted, None)
        account = _accepted(plugin.check(values)).account
        assert account is not None
        connection_id = self.new_id()
        encrypted = self._encrypt(caller.workspace_id, connection_id, values)
        connection = NewConnection(connection_id, channel, clean, account, encrypted)
        record = self.store.create(caller.workspace_id, connection, max_per_workspace=self.max_per_workspace())
        return self._view(caller.workspace_id, record, ())

    def update(
        self,
        caller: AdminCaller,
        connection_id: ConnectionId,
        name: str | None = None,
        submitted: Mapping[str, str] | None = None,
    ) -> ConnectionView:
        """Rename, or replace the credentials after the platform accepts them (masked secrets keep their value).

        Raises `ConnectionNotFoundError`, `InvalidConnectionError`, `InvalidCredentialsInputError`,
        `ConnectionCredentialsInvalidError`, `ChannelUnreachableError`, or the store's errors.
        """
        ws = caller.workspace_id
        record = self.store.get(ws, connection_id)
        change = ConnectionChange(name=None if name is None else _name(name))
        if submitted is not None:
            plugin = self.catalog.get(record.channel)
            values = merge_and_validate(plugin.manifest.credential_schema, submitted, self._values(ws, connection_id))
            account = _accepted(plugin.check(values)).account
            change = ConnectionChange(
                name=change.name,
                account=account,
                encrypted_credentials=self._encrypt(ws, connection_id, values),
                status=ConnectionStatus.WORKING,
            )
        self.store.update(ws, connection_id, change)
        if submitted is not None and self.on_credentials_changed is not None:
            self.on_credentials_changed(ws, connection_id)
        return self.get(caller, connection_id)

    def check(self, caller: AdminCaller, connection_id: ConnectionId) -> ConnectionView:
        """Check the stored credentials again and record the result; a refusal marks it **Needs attention**.

        Raises `ConnectionNotFoundError` or `ChannelUnreachableError` (nothing is recorded then).
        """
        ws = caller.workspace_id
        record = self.store.get(ws, connection_id)
        result = self.catalog.get(record.channel).check(self._values(ws, connection_id))
        if result.error_kind is ChannelErrorKind.UNAVAILABLE:
            raise ChannelUnreachableError(result.message)
        if result.ok:
            change = ConnectionChange(account=result.account, status=ConnectionStatus.WORKING)
        else:
            change = ConnectionChange(status=ConnectionStatus.NEEDS_ATTENTION, last_error=result.message)
        self.store.update(ws, connection_id, change)
        return self.get(caller, connection_id)

    def delete(self, caller: AdminCaller, connection_id: ConnectionId) -> None:
        """Raises `ConnectionNotFoundError`, or `ConnectionInUseError` while a deployment or workflow uses it."""
        self.store.get(caller.workspace_id, connection_id)
        used_by = self.usages.of(caller.workspace_id).get(connection_id, ())
        if used_by:
            raise ConnectionInUseError(used_by)
        self.store.delete(caller.workspace_id, connection_id)

    def recent_chats(self, caller: AdminCaller, connection_id: ConnectionId) -> list[ChatInfo]:
        """Chats the bot has seen lately, merging recorded deployment chats with live platform chats."""
        ws = caller.workspace_id
        record = self.store.get(ws, connection_id)
        recorded = self.seen_chats.list(ws, connection_id) if self.seen_chats is not None else []
        try:
            live = self.catalog.get(record.channel).recent_chats(self._values(ws, connection_id))
        except ChannelSendError as error:
            if error.kind == "credentials":
                self._needs_attention(ws, connection_id, error.message)
                raise ConnectionCredentialsInvalidError(error.message) from error
            if error.kind == "refused":
                if recorded:
                    return recorded
                raise ChannelRefusedError(error.message) from error
            if recorded:
                return recorded
            raise ChannelUnreachableError(error.message) from error
        merged: dict[str, ChatInfo] = {c.id: c for c in recorded}
        for chat in live:
            merged.setdefault(chat.id, chat)
        return list(merged.values())

    def prepare(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, text: str, *, markdown: bool
    ) -> list[OutgoingMessage]:
        """`text` as the connection's platform will send it. Raises `ConnectionNotFoundError`."""
        record = self.store.get(workspace_id, connection_id)
        return self.catalog.get(record.channel).prepare(text, markdown=markdown)

    def compose(
        self,
        workspace_id: WorkspaceId,
        connection_id: ConnectionId,
        text: str,
        extras: Extras,
        *,
        markdown: bool,
    ) -> list[OutgoingMessage]:
        """`text` and what goes with it, as messages. Raises `ConnectionNotFoundError` or `ComposeError`."""
        parts = self.prepare(workspace_id, connection_id, text, markdown=markdown)
        record = self.store.get(workspace_id, connection_id)
        limit = self.catalog.get(record.channel).manifest.max_caption_length
        return compose(parts, extras, caption_limit=limit)

    def replace_text(
        self,
        workspace_id: WorkspaceId,
        connection_id: ConnectionId,
        chat: str,
        message_id: str,
        message: OutgoingMessage,
    ) -> None:
        """Change a message sent through the connection. Raises as `deliver`."""
        with self._watched(workspace_id, connection_id) as plugin:
            plugin.replace_text(self._values(workspace_id, connection_id), chat, message_id, message)

    def deliver(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, chat: str, message: OutgoingMessage
    ) -> str:
        """Send one prepared message for another slice (a workflow); returns the platform's message id.

        Raises `ConnectionNotFoundError` or `ChannelSendError`; revoked credentials also mark the connection
        **Needs attention** (spec P4-08, item 6)."""
        with self._watched(workspace_id, connection_id) as plugin:
            return plugin.send(self._values(workspace_id, connection_id), chat, message)

    @contextmanager
    def _watched(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> Generator[ChannelPlugin]:
        record = self.store.get(workspace_id, connection_id)
        try:
            yield self.catalog.get(record.channel)
        except ChannelSendError as error:
            if error.kind == "credentials":
                self._needs_attention(workspace_id, connection_id, error.message)
            raise

    def credentials(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> CredentialValues:
        """For other slices sending or receiving through the connection; never expose the result to a client."""
        return self._values(workspace_id, connection_id)

    def plugin(self, channel: str) -> ChannelPlugin:
        return self.catalog.get(channel)

    def _needs_attention(self, ws: WorkspaceId, connection_id: ConnectionId, reason: str) -> None:
        self.store.update(
            ws, connection_id, ConnectionChange(status=ConnectionStatus.NEEDS_ATTENTION, last_error=reason)
        )

    def _view(self, ws: WorkspaceId, record: ConnectionRecord, used_by: tuple) -> ConnectionView:
        schema = self.catalog.get(record.channel).manifest.credential_schema
        masked = mask_values(schema, self._values(ws, record.id))
        return ConnectionView(record=record, credentials=masked, used_by=tuple(used_by))

    def _values(self, ws: WorkspaceId, connection_id: ConnectionId) -> CredentialValues:
        encrypted = self.store.encrypted_credentials(ws, connection_id)
        decoded = json.loads(self.cipher.decrypt(encrypted, _context(ws, connection_id)))
        return {str(k): str(v) for k, v in decoded.items()}

    def _encrypt(self, ws: WorkspaceId, connection_id: ConnectionId, values: CredentialValues) -> str:
        return self.cipher.encrypt(json.dumps(dict(values)), _context(ws, connection_id))


def _name(name: str) -> str:
    clean = name.strip()
    if not clean or len(clean) > MAX_NAME_LENGTH:
        raise InvalidConnectionError
    return clean


def _accepted(result: ChannelCheck) -> ChannelCheck:
    if result.ok and result.account is not None:
        return result
    if result.error_kind is ChannelErrorKind.UNAVAILABLE:
        raise ChannelUnreachableError(result.message)
    raise ConnectionCredentialsInvalidError(result.message)


def _context(workspace_id: WorkspaceId, connection_id: ConnectionId) -> str:
    return f"channel-connection:{workspace_id}:{connection_id}"
