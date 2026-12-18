"""Channel connections and seen chats (specs P4-08, P4-12)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.channels import ConnectionStatus
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import EnumText, LongText, StringUUID

CHANNEL_NAME_LENGTH = 64
CONNECTION_NAME_LENGTH = 100
ACCOUNT_ID_LENGTH = 128
ACCOUNT_NAME_LENGTH = 255
LAST_ERROR_LENGTH = 500
CHAT_ID_LENGTH = 128
CHAT_KIND_LENGTH = 32


class ChannelConnection(IdMixin, TimestampMixin, TypeBase):
    """Invariant: `encrypted_credentials` is ciphertext bound to (`workspace_id`, `id`); never plaintext.

    (`channel`, `account_id`) is unique across the whole installation, not per workspace: a platform delivers an
    account's incoming messages to one place only, so the same bot connected twice would steal its messages.
    """

    __tablename__ = "channel_connections"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name"),
        UniqueConstraint("channel", "account_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(CHANNEL_NAME_LENGTH))
    name: Mapped[str] = mapped_column(String(CONNECTION_NAME_LENGTH))
    account_id: Mapped[str] = mapped_column(String(ACCOUNT_ID_LENGTH))
    account_name: Mapped[str] = mapped_column(String(ACCOUNT_NAME_LENGTH))
    encrypted_credentials: Mapped[str] = mapped_column(LongText)
    account_username: Mapped[str | None] = mapped_column(String(ACCOUNT_NAME_LENGTH), default=None)
    status: Mapped[ConnectionStatus] = mapped_column(EnumText(ConnectionStatus), default=ConnectionStatus.WORKING)
    last_error: Mapped[str | None] = mapped_column(String(LAST_ERROR_LENGTH), default=None)


class ChannelSeenChat(IdMixin, TypeBase):
    """A person, group, or channel that wrote to a deployed bot (spec P4-08 item 8 & 18, P4-12)."""

    __tablename__ = "channel_seen_chats"
    __table_args__ = (
        UniqueConstraint("connection_id", "chat_id"),
        Index("ix_channel_seen_chats_ws_conn", "workspace_id", "connection_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    connection_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("channel_connections.id", ondelete="CASCADE"))
    chat_id: Mapped[str] = mapped_column(String(CHAT_ID_LENGTH))
    kind: Mapped[str] = mapped_column(String(CHAT_KIND_LENGTH))
    title: Mapped[str] = mapped_column(String(ACCOUNT_NAME_LENGTH))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    username: Mapped[str | None] = mapped_column(String(ACCOUNT_NAME_LENGTH), default=None)
