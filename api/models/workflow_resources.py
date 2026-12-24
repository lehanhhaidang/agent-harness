"""Workspace-scoped resources. Tables and deduplication state outlive individual runs."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import JSONColumn, StringUUID


class WorkflowFile(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "workflow_files"
    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    run_id: Mapped[UUID | None] = mapped_column(StringUUID)
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class WorkflowTable(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "workflow_tables"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    definition: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)


class WorkflowTableRow(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "workflow_table_rows"
    __table_args__ = (UniqueConstraint("table_id", "business_key"),)
    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    table_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflow_tables.id", ondelete="CASCADE"))
    business_key: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    revision: Mapped[int] = mapped_column(Integer, default=1)


class WorkflowClaim(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "workflow_claims"
    __table_args__ = (UniqueConstraint("workflow_id", "digest"),)
    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    workflow_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"))
    node: Mapped[str] = mapped_column(String(100))
    digest: Mapped[str] = mapped_column(String(64))
    run_id: Mapped[UUID] = mapped_column(StringUUID, index=True)
    state: Mapped[str] = mapped_column(String(20), default="pending")


class WorkflowMark(IdMixin, TimestampMixin, TypeBase):
    """The highest number or latest time a step has handled. The pending one counts once its run has ended."""

    __tablename__ = "workflow_marks"
    __table_args__ = (UniqueConstraint("workflow_id", "node"),)
    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    workflow_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"))
    node: Mapped[str] = mapped_column(String(100))
    mode: Mapped[str] = mapped_column(String(20))
    value: Mapped[str | None] = mapped_column(String(64), default=None)
    pending_value: Mapped[str | None] = mapped_column(String(64), default=None)
    pending_run_id: Mapped[UUID | None] = mapped_column(StringUUID, default=None, index=True)
