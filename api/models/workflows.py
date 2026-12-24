"""Workflows of a workspace and their published versions (spec P4-05)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from enums.workflows import NodeRunStatus, RunTrigger, WorkflowRequestStatus, WorkflowRunStatus
from libs.clock import utcnow
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import EnumText, JSONColumn, LongText, StringUUID

STEP_KEY_LENGTH = 100
"""A node key (40), or `<container>:<number>:<node>` for a step inside a container."""
WORKFLOW_NAME_LENGTH = 100


class Workflow(IdMixin, TimestampMixin, TypeBase):
    """Invariants: `name` is unique in the workspace; `enabled` only with a `published_version`, which names a row
    of `workflow_versions` of this workflow."""

    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("workspace_id", "name"), UniqueConstraint("workspace_id", "import_request"))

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
    listens: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    """The published version listens to a stream of events."""
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, index=True)
    """When the published schedule fires next; None while off or without a schedule."""
    error_workflow_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("workflows.id", ondelete="SET NULL"), index=True, default=None
    )
    """Source of final errors selected by this workflow's published Start node."""
    webhook_token: Mapped[str | None] = mapped_column(String(64), default=None, unique=True)
    """The secret part of `/hooks/workflows/{token}`; shown to admins so they can copy the address."""
    form_token: Mapped[str | None] = mapped_column(String(64), default=None, unique=True)
    """The secret part of the public form's address. Not the webhook's, so that sharing one never gives the other."""
    import_digest: Mapped[str | None] = mapped_column(String(64), default=None)
    import_request: Mapped[UUID | None] = mapped_column(StringUUID, default=None)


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


class WorkflowRun(IdMixin, TimestampMixin, TypeBase):
    """One run. Invariants: `graph` is the graph it started with and never changes; a run in a terminal status
    never changes again."""

    __tablename__ = "workflow_runs"
    __table_args__ = (
        Index("ix_workflow_runs_workspace_id_workflow_id_created_at", "workspace_id", "workflow_id", "created_at"),
        Index("ix_workflow_runs_notify_pending", "finished_at", postgresql_where=text("notify_pending")),
        Index("ix_workflow_runs_report_pending", "finished_at", postgresql_where=text("report_pending")),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    workflow_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"))
    version: Mapped[int | None] = mapped_column(Integer)
    trigger: Mapped[RunTrigger] = mapped_column(EnumText(RunTrigger))
    status: Mapped[WorkflowRunStatus] = mapped_column(EnumText(WorkflowRunStatus))
    graph: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    start: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    started_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    error_message: Mapped[str | None] = mapped_column(LongText, default=None)
    execution: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    stop_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    working_ms: Mapped[int] = mapped_column(Integer, default=0)
    notify_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    """Set together with a failure that error handlers must hear about; cleared once their runs are stored."""
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    report: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict, server_default=text("'{}'"))
    """What to tell the conversation it was started from (`Report`); empty when nothing is to be told."""
    report_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    """Cleared once the conversation was told."""
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True, default=None)
    """What a waiting webhook call is answered (`Reply`), and by which step."""


class WorkflowNodeRun(IdMixin, TimestampMixin, TypeBase):
    """A node of a run: one row per run and node key."""

    __tablename__ = "workflow_node_runs"
    __table_args__ = (UniqueConstraint("run_id", "node_key"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflow_runs.id", ondelete="CASCADE"))
    node_key: Mapped[str] = mapped_column(String(STEP_KEY_LENGTH))
    status: Mapped[NodeRunStatus] = mapped_column(EnumText(NodeRunStatus))
    handle: Mapped[str | None] = mapped_column(String(32), default=None)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    error_message: Mapped[str | None] = mapped_column(LongText, default=None)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    ports: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    item_counts: Mapped[dict[str, int]] = mapped_column(JSONColumn, default_factory=dict)
    """Items per output port, so that showing a run does not read its data."""
    signature: Mapped[str | None] = mapped_column(String(64), default=None)
    """The draft settings that made the result; null when test data stood in, or outside draft tests."""
    wake_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, index=True)
    waiting_on: Mapped[UUID | None] = mapped_column(StringUUID, default=None, index=True)
    """The agent run or the request a `waiting` node waits on."""


class WorkflowRequest(IdMixin, TimestampMixin, TypeBase):
    """What a waiting node asks owners and admins (spec P4-05, item 9). Deciding is a conditional write from
    `pending`, so two admins cannot both decide."""

    __tablename__ = "workflow_requests"
    __table_args__ = (Index("ix_workflow_requests_workspace_id_status", "workspace_id", "status"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflow_runs.id", ondelete="CASCADE"), index=True)
    node_key: Mapped[str] = mapped_column(String(STEP_KEY_LENGTH))
    kind: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(LongText)
    details: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default=WorkflowRequestStatus.PENDING)
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, default=None)
    decided_by: Mapped[str | None] = mapped_column(String(64), default=None)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    conversation_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("conversations.id", ondelete="SET NULL"), index=True, default=None
    )
    """Where the person was asked, when a Reply step asks them instead of the admins (spec W10-11)."""


class WorkflowPin(IdMixin, TimestampMixin, TypeBase):
    """A test fixture belongs to one editor. Production versions never include pins."""

    __tablename__ = "workflow_pins"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "workflow_id", "account_id", "node_key", "handle", name="uq_workflow_pin_owner_port"
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    workflow_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"))
    account_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("accounts.id", ondelete="CASCADE"))
    node_key: Mapped[str] = mapped_column(String(40))
    handle: Mapped[str] = mapped_column(String(32))
    signature: Mapped[str] = mapped_column(String(64))
    outputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    source_run_id: Mapped[UUID | None] = mapped_column(StringUUID, default=None)


class WorkflowNodeAttempt(IdMixin, TimestampMixin, TypeBase):
    """Immutable on completion. A resumed wait updates the same attempt."""

    __tablename__ = "workflow_node_attempts"
    __table_args__ = (UniqueConstraint("run_id", "node_key", "attempt", name="uq_workflow_node_attempt"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflow_runs.id", ondelete="CASCADE"))
    node_key: Mapped[str] = mapped_column(String(STEP_KEY_LENGTH))
    attempt: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32))
    status: Mapped[NodeRunStatus] = mapped_column(EnumText(NodeRunStatus))
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    resolution: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, default=None)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    ports: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    error_message: Mapped[str | None] = mapped_column(LongText, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
