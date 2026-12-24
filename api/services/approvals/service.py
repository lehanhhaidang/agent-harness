"""Approval use cases: pause a run, decide or answer, expire, and continue (specs P3-07, items 1-8, and P4-01)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from domain.inputs.forms import (
    InputProblemError,
    check_choice,
    check_values,
    masked,
    public_schema,
    secret_handlers,
)
from domain.tools.calls import argument_descriptions, arguments_hash
from enums.approvals import ApprovalDecision, ApprovalStatus, InputAction, InputAsker, InputKind
from enums.tool_policy import ToolApprover
from enums.tools import ToolErrorCode
from libs.caller import AdminCaller, ChatCaller, EndUserCaller
from services.approvals.contracts import (
    TIMED_OUT,
    AlreadyDecidedError,
    ApprovalId,
    ApprovalNotFoundError,
    ApprovalRecord,
    ApprovalStore,
    ApprovalView,
    Deciding,
    InvalidInputError,
    NewApproval,
    NotApproverError,
    SecretHandler,
    Settled,
    WorkflowStopper,
)
from services.chat.contracts import (
    AnsweredQuestion,
    ConversationId,
    DecidedCall,
    InputAnswer,
    InputAsk,
    InputOption,
    NewPause,
    PausedRun,
    PendingCall,
    ResumeQueue,
    RunEventStream,
    RunId,
    RunRecord,
    RunTool,
    ToolOutcome,
)
from services.chat.events import InputOptionView, InputRequest, Stopped

OPEN = frozenset({ApprovalStatus.PENDING})
DECIDED = frozenset(ApprovalStatus) - OPEN
MAX_LISTED = 100
EXPIRE_BATCH = 200
LOST_AFTER = timedelta(minutes=10)
"""A queued run that neither ended nor paused again after this long is queued again; duplicates are harmless."""
QUESTION_TIMEOUT_SECONDS = 30 * 60
"""Suggested wait for a question, as for an end-user approval (spec P4-01, item 7)."""
STATUS_OF_ACTION = {
    InputAction.ACCEPT: ApprovalStatus.ANSWERED,
    InputAction.DECLINE: ApprovalStatus.DECLINED,
    InputAction.CANCEL: ApprovalStatus.CANCELLED,
}
ACTION_OF_STATUS = {status: action for action, status in STATUS_OF_ACTION.items()}
DECISION_OF_ACTION = {InputAction.ACCEPT: ApprovalDecision.APPROVE, InputAction.DECLINE: ApprovalDecision.REJECT}


@dataclass(frozen=True, slots=True)
class ApprovalService:
    """Implements the chat's `RunPauses`.

    Invariants:
    - A request is decided once, by its approver or by its timeout.
    - A run is queued once, after its last open request is decided. If that message is lost, `expire_due` sends it
      again.
    - A secret value goes to its handler before anything is stored, and only `"provided"` is stored.
    """

    store: ApprovalStore
    queue: ResumeQueue
    events: RunEventStream
    clock: Callable[[], datetime]
    new_id: Callable[[], UUID]
    secrets: Mapping[str, SecretHandler] = field(default_factory=dict)
    """Secret handlers by name."""
    question_timeout_seconds: int = QUESTION_TIMEOUT_SECONDS
    """Where the tool's attachment sets none."""
    workflows: WorkflowStopper | None = None
    """Needed only to stop workflows together with the chat that waits for them (spec W10-03)."""

    # ---------- a run ----------

    def pause(self, pause: NewPause) -> tuple[InputRequest, ...]:
        """What people are asked. Waits for workflows are stored too, but asked of nobody."""
        now = self.clock()
        requests = tuple(
            request for call, tool in pause.calls if (request := self._request(call, tool, now)) is not None
        )
        if not self.store.pause(pause, requests):
            return ()
        for request in requests:
            if request.waiting_on is not None:
                self.workflow_ended(request.waiting_on)  # it may have ended before the wait was stored
        return tuple(_input_request(r) for r in requests if r.kind is not InputKind.WORKFLOW)

    def _request(self, call: PendingCall, tool: RunTool, now: datetime) -> NewApproval | None:
        base = NewApproval(
            id=ApprovalId(self.new_id()),
            call_id=call.call_id,
            tool=call.tool,
            arguments=call.arguments,
            arguments_hash=arguments_hash(call.arguments),
            approver=ToolApprover.END_USER,
            on_timeout=ApprovalDecision.REJECT,
            expires_at=now,
            label=tool.label,
        )
        if call.wait is not None:
            return replace(
                base,
                kind=InputKind.WORKFLOW,
                asker=InputAsker.TOOL,
                waiting_on=call.wait.run_id,
                request={"stop_with_chat": call.wait.stop_with_chat},
                expires_at=now + timedelta(seconds=call.wait.seconds),
            )
        if call.ask is not None:
            seconds = tool.ask_timeout_seconds or self.question_timeout_seconds
            return _asking(base, call.ask, now + timedelta(seconds=seconds))
        terms = tool.approval
        if terms is None:
            return None
        return replace(
            base,
            approver=terms.approver,
            on_timeout=terms.on_timeout,
            expires_at=now + timedelta(seconds=terms.timeout_seconds),
            descriptions=argument_descriptions(tool.parameters),
        )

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
                DecidedCall(
                    r.call_id,
                    r.tool,
                    r.arguments,
                    r.arguments_hash,
                    refusal_of(r),
                    r.label,
                    answer_of(r),
                    started=r.kind is InputKind.WORKFLOW,
                )
                for r in claimed.requests
            ),
            attempts=claimed.attempts,
        )

    def cancel(self, run_id: RunId) -> bool:
        now = self.clock()
        open_requests = self.store.open_requests(run_id)
        run = self.store.cancel(run_id, now)
        if run is None:
            return False
        for request in open_requests:
            if self.workflows and request.waiting_on and request.request.get("stop_with_chat"):
                self.workflows.stop_for_agent(request.workspace_id, request.waiting_on)
        self.events.publish(run_id, Stopped(run_id=run.run_id, conversation_id=run.conversation_id, created_at=now))
        return True

    def cancel_conversation(self, conversation_id: ConversationId) -> None:
        for run_id in self.store.waiting_runs(conversation_id):
            self.cancel(run_id)

    def open_requests(self, run: RunRecord) -> tuple[InputRequest, ...]:
        """What the run waits for, as its end user may see it. The caller has checked who owns the run."""
        return tuple(
            _input_request(r) for r in self.store.open_requests(run.run_id) if r.kind is not InputKind.WORKFLOW
        )

    def answered_questions(self, run_ids: Sequence[RunId]) -> dict[RunId, tuple[AnsweredQuestion, ...]]:
        """The decided questions of runs the caller already read as their owner, for the conversation history."""
        return {
            run_id: tuple(_answered(r) for r in records) for run_id, records in self.store.answered(run_ids).items()
        }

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
            status=STATUS_OF_DECISION[decision],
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
            status=STATUS_OF_DECISION[decision],
            decided_by=f"end_user:{caller.end_user_id}",
            approver=ToolApprover.END_USER,
            workspace_id=caller.workspace_id,
            run_id=run.run_id,
        )
        return self._apply(request_id, deciding)

    def answer(
        self,
        caller: ChatCaller,
        run: RunRecord,
        request_id: ApprovalId,
        action: InputAction,
        content: Mapping[str, Any] | None = None,
    ) -> ApprovalRecord:
        """The end user answers a request of their own `run`, which the caller read as that user (spec P4-01, 3-6).

        An approval is decided as by `confirm`: accept approves, decline rejects. A question's content is checked
        against it, and its secret values go to their handlers before anything is stored. Raises
        `ApprovalNotFoundError`, `NotApproverError`, `AlreadyDecidedError`, or `InvalidInputError`.
        """
        if run.owner.end_user_id != caller.end_user_id:
            raise NotApproverError
        request = self.store.find(request_id, caller.workspace_id, run.run_id)
        if request is None or request.kind is InputKind.WORKFLOW:
            raise ApprovalNotFoundError
        if request.kind is InputKind.APPROVAL:
            if action is InputAction.CANCEL:
                raise InvalidInputError("action", "an approval is accepted or declined")
            return self.confirm(caller, run, request_id, DECISION_OF_ACTION[action])
        if request.status is not ApprovalStatus.PENDING:
            raise AlreadyDecidedError(request.status, expired=request.decided_by == TIMED_OUT)
        if action is not InputAction.ACCEPT and content:
            raise InvalidInputError("content", "is only sent with accept")
        stored = self._accepted(caller, run, request, content) if action is InputAction.ACCEPT else None
        deciding = Deciding(
            status=STATUS_OF_ACTION[action],
            decided_by=f"end_user:{caller.end_user_id}",
            approver=ToolApprover.END_USER,
            workspace_id=caller.workspace_id,
            run_id=run.run_id,
            answer=stored,
            questions=True,
        )
        return self._apply(request_id, deciding)

    def _accepted(
        self, caller: ChatCaller, run: RunRecord, request: ApprovalRecord, content: Mapping[str, Any] | None
    ) -> dict[str, Any]:
        """The content to store: checked, with every secret value handed to its handler and masked."""
        try:
            if request.kind is InputKind.CONFIRM:
                if content:
                    raise InputProblemError("content", "a confirmation carries no content")
                return {}
            if request.kind is InputKind.CHOOSE:
                ids = [option["id"] for option in request.request.get("options", [])]
                return check_choice(content, ids, multiple=bool(request.request.get("multiple")))
            schema = request.request["schema"]
            values = check_values(schema, content)
        except InputProblemError as problem:
            raise InvalidInputError(problem.field, problem.rule) from problem
        handlers = secret_handlers(schema)
        if handlers and not isinstance(caller, EndUserCaller):
            raise NotApproverError("Sign in to answer a form that asks for a secret.")
        for name, handler_name in handlers.items():
            value = values.get(name)
            if value is None:
                continue
            handler = self.secrets.get(handler_name)
            others = {k: v for k, v in values.items() if k not in handlers}
            failed = "unavailable" if handler is None else handler.store(caller, run, value, others)
            if failed is not None:
                raise InvalidInputError(name, failed)
        return masked(values, tuple(handlers))

    def workflow_ended(self, workflow_run: UUID) -> None:
        """Queue the chat run that waits for this workflow run, once it ended. Safe to repeat."""
        for run_id in self.store.end_waits(self.clock(), EXPIRE_BATCH, workflow_run):
            self.queue.enqueue_resume(run_id)

    def expire_due(self) -> list[RunId]:
        """Run every minute: apply timeouts, end waits whose workflow ended unnoticed, and queue again runs whose
        resume got lost. Safe to run twice."""
        now = self.clock()
        ended = self.store.end_waits(now, EXPIRE_BATCH)
        runs = [*ended, *self.store.expire(now, EXPIRE_BATCH), *self.store.lost_resumes(now - LOST_AFTER, now)]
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


STATUS_OF_DECISION = {
    ApprovalDecision.APPROVE: ApprovalStatus.APPROVED,
    ApprovalDecision.REJECT: ApprovalStatus.REJECTED,
}


def refusal_of(request: ApprovalRecord) -> ToolOutcome | None:
    """What the model is told about a request that was not approved; None for an approved one or a question."""
    if request.status is ApprovalStatus.APPROVED or request.kind is not InputKind.APPROVAL:
        return None
    if request.decided_by == TIMED_OUT:
        return ToolOutcome.error(
            ToolErrorCode.APPROVAL_EXPIRED, "Nobody approved this action in time. It was not done."
        )
    if request.approver is ToolApprover.END_USER:
        return ToolOutcome.error(ToolErrorCode.APPROVAL_REJECTED, "The user did not confirm this action.")
    reason = f" Reason: {request.reason}" if request.reason else ""
    return ToolOutcome.error(ToolErrorCode.APPROVAL_REJECTED, f"The administrator did not approve this action.{reason}")


def answer_of(request: ApprovalRecord) -> InputAnswer | None:
    """What a question's tool, or one that waited for a workflow, runs again with; None for an approval."""
    if request.kind is InputKind.APPROVAL:
        return None
    action = ACTION_OF_STATUS.get(request.status, InputAction.CANCEL)
    content = request.answer if action is InputAction.ACCEPT else None
    return InputAnswer(action=action, content=content, timed_out=request.decided_by == TIMED_OUT)


def _answered(request: ApprovalRecord) -> AnsweredQuestion:
    shown = _question(request)
    return AnsweredQuestion(
        kind=request.kind,
        message=request.message or "",
        answer=answer_of(request) or InputAnswer(InputAction.CANCEL),
        options=tuple(InputOption(o.id, o.label) for o in shown.options),
        multiple=shown.multiple,
        form=shown.form,
    )


def _asking(base: NewApproval, ask: InputAsk, expires_at: datetime) -> NewApproval:
    request: dict[str, Any] = {}
    if ask.kind is InputKind.CHOOSE:
        request = {"options": [{"id": o.id, "label": o.label} for o in ask.options], "multiple": ask.multiple}
    elif ask.kind is InputKind.FORM and ask.schema is not None:
        request = {"schema": dict(ask.schema)}
    return replace(base, expires_at=expires_at, kind=ask.kind, asker=ask.asker, message=ask.message, request=request)


def _input_request(request: NewApproval | ApprovalRecord) -> InputRequest:
    if request.kind is not InputKind.APPROVAL:
        return _question(request)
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


def _question(request: NewApproval | ApprovalRecord) -> InputRequest:
    """A question as the client sees it: what it asks, never the tool's arguments or handler names."""
    schema = request.request.get("schema")
    return InputRequest(
        request_id=request.id,
        tool=request.tool,
        approver=ToolApprover.END_USER,
        expires_at=request.expires_at,
        label=request.label,
        kind=request.kind,
        message=request.message,
        options=[InputOptionView(**option) for option in request.request.get("options", [])],
        multiple=bool(request.request.get("multiple")),
        form=public_schema(schema) if schema else None,
    )
