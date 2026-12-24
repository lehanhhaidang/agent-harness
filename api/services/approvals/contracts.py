"""Records, ports, and errors of the approvals slice: approvals and the other input requests (specs P3-07, P4-01).

Invariants:
- The harness's central one, for approvals: only the approver the tool's policy names may decide. A request for an
  admin is decided by owners and admins of its workspace; a request for the end user, only by the verified end user
  whose run it is.
- A question (`confirm`, `choose`, `form`) is answered only by the end user whose run it is. A visitor who did not
  sign in may answer one without secret fields.
- A secret value reaches only its handler. Nothing in this slice stores, logs, or returns it.
"""

import builtins
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, NewType, Protocol
from uuid import UUID

from enums.approvals import ApprovalDecision, ApprovalStatus, InputAsker, InputKind
from enums.tool_policy import ToolApprover
from libs.caller import AppId, ChatCaller, EndUserId, WorkspaceId
from services.chat.contracts import ConversationId, NewPause, RunId, RunRecord, Turn

ApprovalId = NewType("ApprovalId", UUID)

TIMED_OUT = "system:timeout"
"""`decided_by` of a request nobody decided in time."""
WORKFLOW_ENDED = "system:workflow"
"""`decided_by` of a wait whose workflow run ended."""


@dataclass(frozen=True, slots=True)
class NewApproval:
    id: ApprovalId
    call_id: str
    tool: str
    arguments: Mapping[str, Any]
    arguments_hash: str
    approver: ToolApprover
    on_timeout: ApprovalDecision
    expires_at: datetime
    label: str | None = None
    descriptions: Mapping[str, str] = field(default_factory=dict)
    """What the arguments mean, by dotted path, from the tool's schema when the call was made."""
    kind: InputKind = InputKind.APPROVAL
    asker: InputAsker = InputAsker.POLICY
    message: str | None = None
    """What a question says; None for an approval."""
    request: Mapping[str, Any] = field(default_factory=dict)
    """A question's `options` and `multiple`, or its `schema`; whether a workflow stops with the chat."""
    waiting_on: UUID | None = None
    """The workflow run a `WORKFLOW` request waits for."""


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    id: ApprovalId
    workspace_id: WorkspaceId
    app_id: AppId
    run_id: RunId
    conversation_id: ConversationId
    end_user_id: EndUserId
    call_id: str
    tool: str
    arguments: Mapping[str, Any]
    arguments_hash: str
    approver: ToolApprover
    status: ApprovalStatus
    expires_at: datetime
    created_at: datetime
    decided_by: str | None = None
    """`account:<id>`, `end_user:<id>`, or `TIMED_OUT`."""
    decided_at: datetime | None = None
    reason: str | None = None
    label: str | None = None
    descriptions: Mapping[str, str] = field(default_factory=dict)
    kind: InputKind = InputKind.APPROVAL
    asker: InputAsker = InputAsker.POLICY
    message: str | None = None
    request: Mapping[str, Any] = field(default_factory=dict)
    answer: Mapping[str, Any] | None = None
    """A question's answer content, secret values masked; None otherwise."""
    waiting_on: UUID | None = None


@dataclass(frozen=True, slots=True)
class ApprovalView:
    """A request as the inbox shows it, with why it was made."""

    request: ApprovalRecord
    app_name: str
    user_name: str | None
    """The verified `name` claim, when the host sends one."""
    user_subject: str
    recent: tuple[Turn, ...]
    """The conversation's last turns, oldest first; the last one is the run that waits."""


@dataclass(frozen=True, slots=True)
class ClaimedPause:
    run: RunRecord
    agent_state: Mapping[str, Any]
    system_prompt: str
    provider: str
    model: str
    prompt_version: int
    show_sources: bool
    requests: tuple[ApprovalRecord, ...]
    attempts: int


@dataclass(frozen=True, slots=True)
class Deciding:
    """One person's decision or answer. Exactly one of the two scopes is set."""

    status: ApprovalStatus
    """What the request becomes."""
    decided_by: str
    approver: ToolApprover
    """Who this person is; a request for the other approver is not theirs to decide."""
    workspace_id: WorkspaceId
    run_id: RunId | None = None
    """For an end user: the run, whose ownership was already checked."""
    reason: str | None = None
    answer: Mapping[str, Any] | None = None
    """A question's answer content, secret values already masked."""
    questions: bool = False
    """Whether this decides a question; an approval is only decided as an approval, and the other way round."""


@dataclass(frozen=True, slots=True)
class Settled:
    request: ApprovalRecord
    applied: bool
    """False when the request had been decided already, or had expired: `request` shows the outcome that won."""
    resume: bool
    """This was the run's last open request, and nobody queued the run yet: the caller must."""


class ApprovalStore(Protocol):
    """Each change of a request also records its audit event in the same transaction."""

    def pause(self, pause: NewPause, requests: tuple[NewApproval, ...]) -> bool:
        """Store the state and the requests and move the run RUNNING → WAITING; False when it is not running."""
        ...

    def claim(self, run_id: RunId, now: datetime) -> ClaimedPause | None:
        """Move WAITING → RUNNING when no request is open, or count one more attempt at a run whose worker died."""
        ...

    def cancel(self, run_id: RunId, now: datetime) -> RunRecord | None:
        """Cancel the open requests, drop the state, and move WAITING → STOPPED. None when it is not waiting."""
        ...

    def waiting_runs(self, conversation_id: ConversationId) -> builtins.list[RunId]: ...

    def open_requests(self, run_id: RunId) -> tuple[ApprovalRecord, ...]: ...

    def find(self, request_id: ApprovalId, workspace_id: WorkspaceId, run_id: RunId) -> ApprovalRecord | None:
        """A request of this run, in any status."""
        ...

    def answered(self, run_ids: Sequence[RunId]) -> dict[RunId, tuple[ApprovalRecord, ...]]:
        """The decided questions of these runs, oldest first, for the conversation history."""
        ...

    def list(
        self, workspace_id: WorkspaceId, statuses: frozenset[ApprovalStatus], limit: int
    ) -> tuple[ApprovalView, ...]:
        """Requests an admin decides. Open ones oldest first; decided ones newest first."""
        ...

    def count_open(self, workspace_id: WorkspaceId) -> int:
        """Open requests an admin decides."""
        ...

    def decide(self, request_id: ApprovalId, deciding: Deciding, now: datetime) -> Settled:
        """Locks the run's state, so of several decisions the first wins and only the last one queues the run.

        A request past its expiry gets its timeout outcome instead. Raises `ApprovalNotFoundError`, or
        `NotApproverError` for a request of another approver or of the other family (approval or question).
        """
        ...

    def expire(self, now: datetime, limit: int) -> builtins.list[RunId]:
        """Apply the timeout outcome to requests past their expiry; the runs that must be queued."""
        ...

    def end_waits(self, now: datetime, limit: int, workflow_run: UUID | None = None) -> builtins.list[RunId]:
        """Settle requests whose workflow run has ended or is gone, all or only those of `workflow_run`; the chat
        runs that must be queued. A request is settled once, so repeating this queues nothing twice."""
        ...

    def lost_resumes(self, before: datetime, now: datetime) -> builtins.list[RunId]:
        """Runs queued before `before` that did not finish or pause again; marked as queued now."""
        ...


class WorkflowStopper(Protocol):
    def stop_for_agent(self, workspace_id: WorkspaceId, run_id: UUID) -> None:
        """Ask a workflow run an agent started to stop. Does nothing when it ended or is gone."""
        ...


class ApprovalError(Exception):
    """Base error of the approvals slice. `message` is safe to show."""

    message = "The decision could not be saved."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class ApprovalNotFoundError(ApprovalError):
    message = "This request does not exist."


class NotApproverError(ApprovalError):
    message = "This request is not yours to decide."


class InvalidInputError(ApprovalError):
    """An answer that does not fit its question; names the field and the rule, never the value."""

    def __init__(self, field: str | None, rule: str) -> None:
        self.field, self.rule = field, rule
        super().__init__(f"{field}: {rule}" if field else rule)


class SecretHandler(Protocol):
    """Takes a secret value from a form answer (spec P4-01, item 5), registered by name in the composition root.

    It acts for `caller` within the run's workspace and stores the value where it belongs (encrypted), never in
    the request, the run, or a log. `values` are the form's other, non-secret answers (already checked). It returns
    None when the value was stored, or a stable error code that is shown to the person, who may then try again.
    """

    def store(self, caller: ChatCaller, run: RunRecord, value: str, values: Mapping[str, Any]) -> str | None: ...


class AlreadyDecidedError(ApprovalError):
    def __init__(self, status: ApprovalStatus, *, expired: bool) -> None:
        self.status, self.expired = status, expired
        super().__init__("This request has expired." if expired else f"This request was already {status.value}.")
