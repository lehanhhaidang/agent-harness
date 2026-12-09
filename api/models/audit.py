"""The audit log (spec P3-07, items 11 and 12)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from enums.audit import AuditAction, AuditActor
from libs.clock import utcnow
from models.base import IdMixin, TypeBase
from models.types import EnumText, JSONColumn, StringUUID


class AuditEvent(IdMixin, TypeBase):
    """Append-only: no code updates or deletes a row; rows go only when their workspace does.

    `app_id` and `run_id` are plain values, not foreign keys, so deleting an app or a conversation keeps its events.
    """

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_workspace_created", "workspace_id", "created_at", "id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    actor: Mapped[AuditActor] = mapped_column(EnumText(AuditActor))
    action: Mapped[AuditAction] = mapped_column(EnumText(AuditAction, length=64))
    actor_id: Mapped[str | None] = mapped_column(String(64), default=None)
    app_id: Mapped[UUID | None] = mapped_column(StringUUID, default=None)
    run_id: Mapped[UUID | None] = mapped_column(StringUUID, default=None)
    tool: Mapped[str | None] = mapped_column(String(128), default=None)
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True, default=None)
    arguments_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    details: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    """What else explains the event: the call id, a rejection's reason, which settings changed. Never a secret."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default_factory=utcnow, server_default=func.now(), init=False
    )
