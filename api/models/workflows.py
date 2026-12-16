"""Workflows of a workspace and their published versions (spec P4-05)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from libs.clock import utcnow
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import JSONColumn, LongText, StringUUID

WORKFLOW_NAME_LENGTH = 100


class Workflow(IdMixin, TimestampMixin, TypeBase):
    """Invariants: `name` is unique in the workspace; `enabled` only with a `published_version`, which names a row
    of `workflow_versions` of this workflow."""

    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(WORKFLOW_NAME_LENGTH))
    description: Mapped[str] = mapped_column(LongText, default="")
    draft: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    """The graph being edited, `{"nodes": [...], "edges": [...]}`."""
    draft_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default_factory=utcnow)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    published_version: Mapped[int | None] = mapped_column(Integer, default=None)
    created_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )


class WorkflowVersion(IdMixin, TimestampMixin, TypeBase):
    """A published graph. Never changed; deleted only with its workflow."""

    __tablename__ = "workflow_versions"
    __table_args__ = (UniqueConstraint("workflow_id", "version"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    workflow_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    graph: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    published_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )
