"""Conversations, messages, and message attachments."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from enums.chat import MessageStatus
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import CODE_LENGTH, MODEL_LENGTH
from models.types import EnumText, JSONColumn, LongText, StringUUID

TITLE_LENGTH = 255
SCOPE_LENGTH = 255


class Conversation(IdMixin, TimestampMixin, TypeBase):
    """Owner chain: workspace → app → deployment → end user."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index(
            "ix_conversations_workspace_deployment_user",
            "workspace_id",
            "deployment_id",
            "end_user_id",
            "updated_at",
        ),
        Index("ix_conversations_workspace_app_updated", "workspace_id", "app_id", "updated_at", "id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    end_user_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("end_users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str | None] = mapped_column(String(TITLE_LENGTH), default=None)
    scope: Mapped[str | None] = mapped_column(String(SCOPE_LENGTH), default=None)
    """Where a channel user wrote from, such as `private:42`; None outside channels."""


class Message(IdMixin, TimestampMixin, TypeBase):
    """The message id is also the run id used for the event stream and the Celery task.

    Invariant: `status` only moves forward (see `MessageStatus`); usage and latency are set when the run ends.
    `variables` holds the verified caller attributes the prompt template may use, captured when the run starts.
    """

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_deployment_status_created", "workspace_id", "deployment_id", "status", "created_at"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    conversation_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    end_user_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("end_users.id", ondelete="CASCADE"))
    query: Mapped[str] = mapped_column(LongText)
    variables: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """Knowledge chunks given to the model for this answer, in the order they were given."""
    tool_calls: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, default_factory=list, server_default=text("'[]'")
    )
    """Tool calls made for this answer, in call order, with arguments and results (for admins only)."""
    tool_notices: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, default_factory=list, server_default=text("'[]'")
    )
    """Attached tools this run had to leave out, and why (for admins only)."""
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
    parent_run_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("messages.id", ondelete="SET NULL"), default=None, index=True
    )
    """The run that called this app as a tool (spec P3-04); None for a run started by an end user."""


class MessageAttachment(IdMixin, TimestampMixin, TypeBase):
    """An uploaded file attached to a message, ordered by 0-based `position`."""

    __tablename__ = "message_attachments"
    __table_args__ = (
        UniqueConstraint("message_id", "position"),
        Index("ix_message_attachments_workspace_message", "workspace_id", "message_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    message_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("messages.id", ondelete="CASCADE"))
    file_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("files.id", ondelete="RESTRICT"), index=True)
    position: Mapped[int] = mapped_column(Integer)


class ConversationSummary(IdMixin, TimestampMixin, TypeBase):
    """What the messages of a conversation up to `covered_until` said, for prompts only; the messages stay."""

    __tablename__ = "conversation_summaries"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    conversation_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("conversations.id", ondelete="CASCADE"), unique=True
    )
    summary: Mapped[str] = mapped_column(LongText)
    covered_until: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    """Tokens of every summary written for this conversation, added up."""
