"""End users of a deployment: verified users and anonymous visitors, isolated per channel."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import StringUUID

SUBJECT_LENGTH = 255


class EndUser(IdMixin, TimestampMixin, TypeBase):
    """Invariant: one row per (workspace, deployment, subject).

    End users are never merged across deployments unless linked to the same verified
    workspace account (`account_id`, used by `console` and private `standalone`).
    """

    __tablename__ = "end_users"
    __table_args__ = (UniqueConstraint("workspace_id", "deployment_id", "subject"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    subject: Mapped[str] = mapped_column(String(SUBJECT_LENGTH))
    is_anonymous: Mapped[bool] = mapped_column(Boolean)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    account_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="CASCADE"), default=None, index=True
    )
