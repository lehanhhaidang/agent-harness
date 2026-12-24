"""Paused runs, input requests (approvals and questions), and tool executions (specs P3-07 and P4-01)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from enums.approvals import ApprovalDecision, ApprovalStatus, InputAsker, InputKind, ToolExecutionStatus
from enums.tool_policy import ToolApprover
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import CODE_LENGTH, HASH_LENGTH, MODEL_LENGTH
from models.types import EnumText, JSONColumn, LongText, StringUUID

TOOL_NAME_LENGTH = 128
KEY_LENGTH = 255
DECIDED_BY_LENGTH = 64
LABEL_LENGTH = 100


class RunState(IdMixin, TimestampMixin, TypeBase):
    """What a paused run needs to continue as it began: the agent's history, its prompt, and its model.

    Invariants: at most one row per run, deleted when the run ends. `resume_queued_at` is set once per pause, when
    the last request is decided. `resumed_at` is set while a worker continues the run; a row that keeps it
    belongs to a worker that died.
    """

    __tablename__ = "run_states"
    __table_args__ = (UniqueConstraint("run_id"), Index("ix_run_states_resume_queued_at", "resume_queued_at"))

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("messages.id", ondelete="CASCADE"))
    pause: Mapped[int] = mapped_column(Integer)
    """1 for the run's first pause; requests of earlier pauses are history."""
    agent_state: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    system_prompt: Mapped[str] = mapped_column(LongText)
    provider: Mapped[str] = mapped_column(String(CODE_LENGTH))
    model: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    prompt_version: Mapped[int] = mapped_column(Integer)
    show_sources: Mapped[bool] = mapped_column(Boolean)
    resume_queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class ApprovalRequest(IdMixin, TimestampMixin, TypeBase):
    """One tool call that waits, or waited: for a person (an approval or a question) or a workflow run (`kind`).

    The class keeps its P3 name; the table is `input_requests` since P4-01.

    Invariants:
    - `status` leaves `pending` once; `decided_by` and `decided_at` are set at that moment.
    - `answer` never holds a secret value: secret fields read `"provided"`.
    """

    __tablename__ = "input_requests"
    __table_args__ = (
        UniqueConstraint("run_id", "pause", "call_id"),
        Index("ix_input_requests_workspace_status_created", "workspace_id", "status", "created_at"),
        Index("ix_input_requests_status_expires", "status", "expires_at"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("messages.id", ondelete="CASCADE"))
    conversation_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    end_user_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("end_users.id", ondelete="CASCADE"))
    pause: Mapped[int] = mapped_column(Integer)
    call_id: Mapped[str] = mapped_column(String(KEY_LENGTH))
    tool: Mapped[str] = mapped_column(String(TOOL_NAME_LENGTH))
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    """The validated arguments: exactly what the tool receives when the call is approved."""
    arguments_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    approver: Mapped[ToolApprover] = mapped_column(EnumText(ToolApprover))
    on_timeout: Mapped[ApprovalDecision] = mapped_column(EnumText(ApprovalDecision))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[ApprovalStatus] = mapped_column(EnumText(ApprovalStatus), default=ApprovalStatus.PENDING)
    decided_by: Mapped[str | None] = mapped_column(String(DECIDED_BY_LENGTH), default=None)
    """`account:<id>`, `end_user:<id>`, or `system:timeout`."""
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    reason: Mapped[str | None] = mapped_column(LongText, nullable=True, default=None)
    label: Mapped[str | None] = mapped_column(String(LABEL_LENGTH), default=None)
    argument_descriptions: Mapped[dict[str, str]] = mapped_column(
        JSONColumn, default_factory=dict, server_default=text("'{}'")
    )
    kind: Mapped[InputKind] = mapped_column(
        EnumText(InputKind), default=InputKind.APPROVAL, server_default=InputKind.APPROVAL.value
    )
    asker: Mapped[InputAsker] = mapped_column(
        EnumText(InputAsker), default=InputAsker.POLICY, server_default=InputAsker.POLICY.value
    )
    message: Mapped[str | None] = mapped_column(LongText, nullable=True, default=None)
    """What a question says; None for an approval."""
    request: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict, server_default=text("'{}'"))
    """A question's `options` and `multiple`, or its `schema`, as asked (handler names included)."""
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True, default=None)
    """A question's answer content; None for an approval and for a question not answered with values."""
    waiting_on: Mapped[UUID | None] = mapped_column(StringUUID, nullable=True, default=None, index=True)
    """The workflow run a `workflow` request waits for."""


class ToolExecution(IdMixin, TimestampMixin, TypeBase):
    """Invariant: one row per idempotency key, inserted before the tool runs, so no call is made twice."""

    __tablename__ = "tool_executions"
    __table_args__ = (UniqueConstraint("key"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(KEY_LENGTH))
    tool: Mapped[str] = mapped_column(String(TOOL_NAME_LENGTH))
    arguments_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    status: Mapped[ToolExecutionStatus] = mapped_column(
        EnumText(ToolExecutionStatus), default=ToolExecutionStatus.STARTED
    )
    result: Mapped[str] = mapped_column(LongText, default="")
    error_code: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, default_factory=list)
    """Knowledge chunks the call found, as on the message."""
