"""End users of an app: people signed in on the host site, and anonymous visitors."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import StringUUID

SUBJECT_LENGTH = 255


class EndUser(IdMixin, TimestampMixin, TypeBase):
    """Invariant: one row per (app, subject).

    `subject` is the host token's `sub` for signed-in users, or `anonymous:<session id>` for visitors.
    """

    __tablename__ = "end_users"
    __table_args__ = (UniqueConstraint("app_id", "subject"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    subject: Mapped[str] = mapped_column(String(SUBJECT_LENGTH))
    is_anonymous: Mapped[bool] = mapped_column(Boolean)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
