"""Approval use cases: pause a run, decide, expire, and continue (spec P3-07, items 1-8)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from domain.tools.calls import argument_descriptions, arguments_hash
from enums.approvals import ApprovalDecision, ApprovalStatus
from enums.tool_policy import ToolApprover
from enums.tools import ToolErrorCode
from libs.caller import AdminCaller, ChatCaller, EndUserCaller
from services.approvals.contracts import (
    TIMED_OUT,
    AlreadyDecidedError,
    ApprovalId,
    ApprovalRecord,
    ApprovalStore,
    ApprovalView,
    Deciding,
    NewApproval,
    NotApproverError,
    Settled,
)
from services.chat.contracts import (
    ConversationId,
    DecidedCall,
    NewPause,
    PausedRun,
    ResumeQueue,
    RunEventStream,
    RunId,
    RunRecord,
    ToolOutcome,
)
from services.chat.events import InputRequest, Stopped

OPEN = frozenset({ApprovalStatus.PENDING})
DECIDED = frozenset(ApprovalStatus) - OPEN
MAX_LISTED = 100
EXPIRE_BATCH = 200
LOST_AFTER = timedelta(minutes=10)
"""A queued run that neither ended nor paused again after this long is queued again; duplicates are harmless."""


@dataclass(frozen=True, slots=True)
class ApprovalService:
    """Implements the chat's `RunPauses`.

    Invariants:
    - A request is decided once, by its approver or by its timeout.
    - A run is queued once, after its last open request is decided. If that message is lost, `expire_due` sends it
      again.
    """

    store: ApprovalStore
    queue: ResumeQueue
    events: RunEventStream
    clock: Callable[[], datetime]
    new_id: Callable[[], UUID]

    # ---------- a run ----------

    def pause(self, pause: NewPause) -> tuple[InputRequest, ...]:
        now = self.clock()
        requests = tuple(
            NewApproval(
                id=ApprovalId(self.new_id()),
                call_id=call.call_id,
                tool=call.tool,
                arguments=call.arguments,
                arguments_hash=arguments_hash(call.arguments),
                approver=terms.approver,
                on_timeout=terms.on_timeout,
                expires_at=now + timedelta(seconds=terms.timeout_seconds),
                label=tool.label,
                descriptions=argument_descriptions(tool.parameters),
            )
            for call, tool in pause.calls
            if (terms := tool.approval) is not None
        )
        return tuple(_input_request(r) for r in requests) if self.store.pause(pause, requests) else ()

    def claim(self, run_id: RunId) -> PausedRun | None:
        claimed = self.store.claim(run_id, self.clock())
        if claimed is None:
            return None
        return PausedRun(
            run=claimed.run,
            agent_state=claimed.agent_state,
            system_prompt=claimed.system_prompt,
            provider=claimed.provider,
            model=claimed.model,
            prompt_version=claimed.prompt_version,
            show_sources=claimed.show_sources,
            decisions=tuple(
                DecidedCall(r.call_id, r.tool, r.arguments, r.arguments_hash, refusal_of(r), r.label)
                for r in claimed.requests
            ),
            attempts=claimed.attempts,
        )

    def cancel(self, run_id: RunId) -> bool:
        now = self.clock()
        run = self.store.cancel(run_id, now)
        if run is None:
            return False
        self.events.publish(run_id, Stopped(run_id=run.run_id, conversation_id=run.conversation_id, created_at=now))
        return True

    def cancel_conversation(self, conversation_id: ConversationId) -> None:
        for run_id in self.store.waiting_runs(conversation_id):
            self.cancel(run_id)

    def open_requests(self, run: RunRecord) -> tuple[InputRequest, ...]:
        """What the run waits for, as its end user may see it. The caller has checked who owns the run."""
        return tuple(_input_request(r) for r in self.store.open_requests(run.run_id))

    # ---------- deciding ----------

    def inbox(self, caller: AdminCaller, *, decided: bool = False, limit: int = 50) -> tuple[ApprovalView, ...]:
        statuses = DECIDED if decided else OPEN
        return self.store.list(caller.workspace_id, statuses, max(1, min(limit, MAX_LISTED)))

    def count_open(self, caller: AdminCaller) -> int:
        return self.store.count_open(caller.workspace_id)

    def decide(
        self, caller: AdminCaller, request_id: ApprovalId, decision: ApprovalDecision, reason: str | None = None
    ) -> ApprovalRecord:
        """Raises `ApprovalNotFoundError`, `NotApproverError`, or `AlreadyDecidedError`."""
        deciding = Deciding(
            decision=decision,
            decided_by=f"account:{caller.account_id}",
            approver=ToolApprover.ADMIN,
            workspace_id=caller.workspace_id,
            reason=(reason or "").strip() or None,
        )
        return self._apply(request_id, deciding)

    def confirm(
        self, caller: ChatCaller, run: RunRecord, request_id: ApprovalId, decision: ApprovalDecision
    ) -> ApprovalRecord:
        """The end user decides about their own `run`, which the caller read as that user.

        Raises as `decide`; `NotApproverError` also for a visitor who did not sign in.
        """
        if not isinstance(caller, EndUserCaller) or run.owner.end_user_id != caller.end_user_id:
            raise NotApproverError
        deciding = Deciding(
            decision=decision,
            decided_by=f"end_user:{caller.end_user_id}",
            approver=ToolApprover.END_USER,
            workspace_id=caller.workspace_id,
            run_id=run.run_id,
        )
        return self._apply(request_id, deciding)

    def expire_due(self) -> list[RunId]:
        """Run every minute: apply timeouts, and queue again runs whose resume got lost. Safe to run twice."""
        now = self.clock()
        runs = [*self.store.expire(now, EXPIRE_BATCH), *self.store.lost_resumes(now - LOST_AFTER, now)]
        for run_id in runs:
            self.queue.enqueue_resume(run_id)
        return runs

    def _apply(self, request_id: ApprovalId, deciding: Deciding) -> ApprovalRecord:
        settled: Settled = self.store.decide(request_id, deciding, self.clock())
        if settled.resume:
            self.queue.enqueue_resume(settled.request.run_id)
        if not settled.applied:
            raise AlreadyDecidedError(settled.request.status, expired=settled.request.decided_by == TIMED_OUT)
        return settled.request


def refusal_of(request: ApprovalRecord) -> ToolOutcome | None:
    """What the model is told about a request that was not approved; None for an approved one."""
    if request.status is ApprovalStatus.APPROVED:
        return None
    if request.decided_by == TIMED_OUT:
        return ToolOutcome.error(
            ToolErrorCode.APPROVAL_EXPIRED, "Nobody approved this action in time. It was not done."
        )
    if request.approver is ToolApprover.END_USER:
        return ToolOutcome.error(ToolErrorCode.APPROVAL_REJECTED, "The user did not confirm this action.")
    reason = f" Reason: {request.reason}" if request.reason else ""
    return ToolOutcome.error(ToolErrorCode.APPROVAL_REJECTED, f"The administrator did not approve this action.{reason}")


def _input_request(request: NewApproval | ApprovalRecord) -> InputRequest:
    confirms = request.approver is ToolApprover.END_USER
    return InputRequest(
        request_id=request.id,
        tool=request.tool,
        approver=request.approver,
        expires_at=request.expires_at,
        arguments=dict(request.arguments) if confirms else None,
        label=request.label,
        descriptions=dict(request.descriptions) if confirms else {},
    )
