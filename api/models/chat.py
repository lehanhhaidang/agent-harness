"""Conversations and messages. One message is one question, its answer, and the run that produced it."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from enums.chat import MessageStatus
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import EnumText, JSONColumn, LongText, StringUUID

ROLE_LENGTH = 64
CODE_LENGTH = 64
MODEL_LENGTH = 200


class Conversation(IdMixin, TimestampMixin, TypeBase):
    """Owner chain: workspace → app → end user. `role` is the role the conversation was started with."""

    __tablename__ = "conversations"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    end_user_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("end_users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(ROLE_LENGTH))


class Message(IdMixin, TimestampMixin, TypeBase):
    """The message id is also the run id used for the event stream and the Celery task.

    Invariant: `status` only moves forward (see `MessageStatus`); usage and latency are set when the run ends.
    `variables` holds the verified caller attributes the prompt template may use, captured when the run starts.
    """

    __tablename__ = "messages"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    end_user_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("end_users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(ROLE_LENGTH))
    query: Mapped[str] = mapped_column(LongText)
    variables: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    role_ids: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """IDs of the caller's roles from the verified widget token; knowledge access is checked with them."""
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """Knowledge chunks given to the model for this answer, in the order they were given."""
    status: Mapped[MessageStatus] = mapped_column(EnumText(MessageStatus), default=MessageStatus.PENDING)
    answer: Mapped[str] = mapped_column(LongText, default="")
    error_code: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    model_provider: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    model_name: Mapped[str | None] = mapped_column(String(MODEL_LENGTH), default=None)
    prompt_version: Mapped[int | None] = mapped_column(Integer, default=None)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
