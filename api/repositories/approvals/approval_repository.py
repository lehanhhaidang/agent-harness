"""SQL implementation of `ApprovalStore`: approvals and the other input requests (specs P3-07 and P4-01).

Lock order in every transaction: the run's `run_states` row, then its message, then its requests. Every change of a
request locks the state row first, so "was that the last open request?" has one answer.
"""

import builtins
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import ColumnElement, CursorResult, and_, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.approvals import ApprovalDecision, ApprovalStatus, InputKind
from enums.audit import AuditAction, AuditActor
from enums.chat import MessageStatus
from enums.tool_policy import ToolApprover
from libs.caller import AppId, EndUserId, WorkspaceId
from models import App, ApprovalRequest, AuditEvent, EndUser, Message, RunState, WorkflowRun
from repositories.audit.audit_repository import audit_row
from repositories.chat.chat_repository import outcome_values, run_record
from services.approvals.contracts import (
    TIMED_OUT,
    WORKFLOW_ENDED,
    ApprovalId,
    ApprovalNotFoundError,
    ApprovalRecord,
    ApprovalView,
    ClaimedPause,
    Deciding,
    NewApproval,
    NotApproverError,
    Settled,
)
from services.audit.contracts import NewAuditEvent
from services.chat.contracts import ConversationId, NewPause, RunId, RunRecord, Turn
from services.workflows.run_contracts import TERMINAL

RECENT_TURNS = 3
STATUS_OF = {ApprovalDecision.APPROVE: ApprovalStatus.APPROVED, ApprovalDecision.REJECT: ApprovalStatus.REJECTED}
APPROVAL_ACTION_OF = {
    ApprovalStatus.APPROVED: AuditAction.APPROVAL_APPROVED,
    ApprovalStatus.REJECTED: AuditAction.APPROVAL_REJECTED,
    ApprovalStatus.CANCELLED: AuditAction.APPROVAL_CANCELLED,
}
QUESTION_ACTION_OF = {
    ApprovalStatus.ANSWERED: AuditAction.INPUT_ANSWERED,
    ApprovalStatus.DECLINED: AuditAction.INPUT_DECLINED,
    ApprovalStatus.CANCELLED: AuditAction.INPUT_CANCELLED,
}
DECIDED_QUESTIONS = (ApprovalStatus.ANSWERED, ApprovalStatus.DECLINED, ApprovalStatus.CANCELLED)


class SqlApprovalStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def pause(self, pause: NewPause, requests: tuple[NewApproval, ...]) -> bool:
        run, owner = pause.run, pause.run.owner
        with self._sessions.begin() as session:
            state = _locked_state(session, run.run_id)
            values = {**outcome_values(pause.outcome), "answer": pause.answer, "status": MessageStatus.WAITING}
            if not _moved(session, run.run_id, MessageStatus.RUNNING, values):
                return False
            number = 1 if state is None else state.pause + 1
            if state is not None:
                session.delete(state)
                session.flush()
            session.add(
                RunState(
                    workspace_id=owner.workspace_id,
                    run_id=run.run_id,
                    pause=number,
                    agent_state=dict(pause.agent_state),
                    system_prompt=pause.system_prompt,
                    provider=pause.outcome.provider or "",
                    model=pause.outcome.model or "",
                    prompt_version=pause.outcome.prompt_version or 0,
                    show_sources=pause.show_sources,
                )
            )
            for new in requests:
                row = _new_row(run, new, number)
                session.add(row)
                if new.kind is InputKind.WORKFLOW:
                    continue  # asks nobody; the ledger audits the call itself
                asked = AuditAction.APPROVAL_REQUESTED if _approves(row) else AuditAction.INPUT_REQUESTED
                session.add(_event(row, asked, AuditActor.MODEL, None))
            return True

    def claim(self, run_id: RunId, now: datetime) -> ClaimedPause | None:
        with self._sessions.begin() as session:
            state = _locked_state(session, run_id)
            if state is None or _open_count(session, state):
                return None
            message = session.get(Message, run_id, with_for_update=True)
            died = message is not None and message.status is MessageStatus.RUNNING and state.resumed_at is not None
            if message is None or not (died or message.status is MessageStatus.WAITING):
                return None
            message.status = MessageStatus.RUNNING
            state.resumed_at = now
            state.attempts += 1
            session.flush()
            requests = session.scalars(
                select(ApprovalRequest)
                .where(ApprovalRequest.run_id == run_id, ApprovalRequest.pause == state.pause)
                .order_by(ApprovalRequest.id)
            )
            return ClaimedPause(
                run=run_record(message),
                agent_state=state.agent_state,
                system_prompt=state.system_prompt,
                provider=state.provider,
                model=state.model,
                prompt_version=state.prompt_version,
                show_sources=state.show_sources,
                requests=tuple(_record(r) for r in requests),
                attempts=state.attempts,
            )

    def cancel(self, run_id: RunId, now: datetime) -> RunRecord | None:
        with self._sessions.begin() as session:
            state = _locked_state(session, run_id)
            if state is None:
                return None
            values = {"status": MessageStatus.STOPPED, "finished_at": now, "updated_at": now}
            if not _moved(session, run_id, MessageStatus.WAITING, values):
                return None
            _cancel_open(session, run_id, now)
            session.delete(state)
            message = session.get(Message, run_id, populate_existing=True)
            return None if message is None else run_record(message)

    def waiting_runs(self, conversation_id: ConversationId) -> builtins.list[RunId]:
        statement = select(Message.id).where(
            Message.conversation_id == conversation_id, Message.status == MessageStatus.WAITING
        )
        with self._sessions() as session:
            return [RunId(run_id) for run_id in session.scalars(statement)]

    def open_requests(self, run_id: RunId) -> tuple[ApprovalRecord, ...]:
        statement = (
            select(ApprovalRequest)
            .where(ApprovalRequest.run_id == run_id, ApprovalRequest.status == ApprovalStatus.PENDING)
            .order_by(ApprovalRequest.id)
        )
        with self._sessions() as session:
            return tuple(_record(row) for row in session.scalars(statement))

    def find(self, request_id: ApprovalId, workspace_id: WorkspaceId, run_id: RunId) -> ApprovalRecord | None:
        statement = select(ApprovalRequest).where(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id,
            ApprovalRequest.run_id == run_id,
        )
        with self._sessions() as session:
            row = session.scalar(statement)
            return None if row is None else _record(row)

    def answered(self, run_ids: Sequence[RunId]) -> dict[RunId, tuple[ApprovalRecord, ...]]:
        if not run_ids:
            return {}
        statement = (
            select(ApprovalRequest)
            .where(
                ApprovalRequest.run_id.in_(run_ids),
                ApprovalRequest.kind.not_in((InputKind.APPROVAL, InputKind.WORKFLOW)),
                ApprovalRequest.status.in_(DECIDED_QUESTIONS),
            )
            .order_by(ApprovalRequest.run_id, ApprovalRequest.pause, ApprovalRequest.id)
        )
        found: dict[RunId, list[ApprovalRecord]] = {}
        with self._sessions() as session:
            for row in session.scalars(statement):
                found.setdefault(RunId(row.run_id), []).append(_record(row))
        return {run_id: tuple(records) for run_id, records in found.items()}

    def list(
        self, workspace_id: WorkspaceId, statuses: frozenset[ApprovalStatus], limit: int
    ) -> tuple[ApprovalView, ...]:
        order = (
            (ApprovalRequest.created_at.asc(), ApprovalRequest.id.asc())
            if ApprovalStatus.PENDING in statuses
            else (ApprovalRequest.decided_at.desc(), ApprovalRequest.id.desc())
        )
        statement = (
            select(ApprovalRequest, App.name, Message.variables, EndUser.subject)
            .join(App, App.id == ApprovalRequest.app_id)
            .join(Message, Message.id == ApprovalRequest.run_id)
            .join(EndUser, EndUser.id == ApprovalRequest.end_user_id)
            .where(*_for_admins(workspace_id), ApprovalRequest.status.in_(statuses))
            .order_by(*order)
            .limit(limit)
        )
        with self._sessions() as session:
            rows = session.execute(statement).all()
            recent = _recent_turns(session, {row[0].run_id for row in rows})
            return tuple(
                ApprovalView(
                    request=_record(request),
                    app_name=app_name,
                    user_name=variables.get("user.name"),
                    user_subject=subject,
                    recent=recent.get(request.run_id, ()),
                )
                for request, app_name, variables, subject in rows
            )

    def count_open(self, workspace_id: WorkspaceId) -> int:
        statement = select(func.count()).where(
            *_for_admins(workspace_id), ApprovalRequest.status == ApprovalStatus.PENDING
        )
        with self._sessions() as session:
            return int(session.scalar(statement) or 0)

    def decide(self, request_id: ApprovalId, deciding: Deciding, now: datetime) -> Settled:
        mine = [ApprovalRequest.id == request_id, ApprovalRequest.workspace_id == deciding.workspace_id]
        if deciding.run_id is not None:
            mine.append(ApprovalRequest.run_id == deciding.run_id)
        with self._sessions.begin() as session:
            found = session.execute(
                select(ApprovalRequest.run_id, ApprovalRequest.approver, ApprovalRequest.kind).where(*mine)
            ).first()
            if found is None:
                raise ApprovalNotFoundError
            run_id, approver, kind = found
            if approver is not deciding.approver or (kind is not InputKind.APPROVAL) is not deciding.questions:
                raise NotApproverError
            state = _locked_state(session, run_id)
            request = session.get(ApprovalRequest, request_id, with_for_update=True)
            if request is None:
                raise ApprovalNotFoundError
            if request.status is not ApprovalStatus.PENDING:
                return Settled(_record(request), applied=False, resume=False)
            applied = now < request.expires_at
            if applied:
                request.answer = None if deciding.answer is None else dict(deciding.answer)
                _settle(session, request, deciding.status, deciding.decided_by, now, deciding.reason)
            else:
                _time_out(session, request, now)
            return Settled(_record(request), applied=applied, resume=_must_queue(session, state, now))

    def expire(self, now: datetime, limit: int) -> builtins.list[RunId]:
        return self._settle_all(ApprovalRequest.expires_at <= now, limit, now, _time_out)

    def end_waits(self, now: datetime, limit: int, workflow_run: UUID | None = None) -> builtins.list[RunId]:
        going_on = select(WorkflowRun.id).where(
            WorkflowRun.id == ApprovalRequest.waiting_on, WorkflowRun.status.not_in(TERMINAL)
        )
        mine = (
            ApprovalRequest.waiting_on.is_not(None)
            if workflow_run is None
            else ApprovalRequest.waiting_on == workflow_run
        )
        return self._settle_all(and_(mine, ~going_on.exists()), limit, now, _end_wait)

    def _settle_all(
        self,
        due: ColumnElement[bool],
        limit: int,
        now: datetime,
        settle: Callable[[Session, ApprovalRequest, datetime], None],
    ) -> builtins.list[RunId]:
        """Settle the open requests that are `due`; the runs that must be queued."""
        found = select(ApprovalRequest.run_id).where(ApprovalRequest.status == ApprovalStatus.PENDING, due)
        with self._sessions() as session:
            run_ids = session.scalars(found.distinct().limit(limit)).all()
        return [RunId(run_id) for run_id in run_ids if self._settle_run(run_id, due, now, settle)]

    def lost_resumes(self, before: datetime, now: datetime) -> builtins.list[RunId]:
        with self._sessions.begin() as session:
            statement = (
                update(RunState)
                .where(RunState.resume_queued_at < before)
                .values(resume_queued_at=now)
                .returning(RunState.run_id)
            )
            return [RunId(run_id) for run_id in session.scalars(statement)]

    def _settle_run(
        self,
        run_id: UUID,
        due: ColumnElement[bool],
        now: datetime,
        settle: Callable[[Session, ApprovalRequest, datetime], None],
    ) -> bool:
        """One transaction per run, so one that fails does not hold up the others. True when it must be queued."""
        with self._sessions.begin() as session:
            state = _locked_state(session, run_id)
            open_ones = (
                select(ApprovalRequest)
                .where(ApprovalRequest.run_id == run_id, ApprovalRequest.status == ApprovalStatus.PENDING, due)
                .with_for_update()
            )
            requests = session.scalars(open_ones).all()
            for request in requests:
                settle(session, request, now)
            return bool(requests) and _must_queue(session, state, now)


def _cancel_open(session: Session, run_id: UUID, now: datetime) -> None:
    """Only the person whose run it is can stop it or delete its conversation, so they are the actor."""
    statement = select(ApprovalRequest).where(
        ApprovalRequest.run_id == run_id, ApprovalRequest.status == ApprovalStatus.PENDING
    )
    for request in session.scalars(statement.with_for_update()):
        _settle(session, request, ApprovalStatus.CANCELLED, f"end_user:{request.end_user_id}", now, None)
    session.flush()


def _locked_state(session: Session, run_id: UUID) -> RunState | None:
    return session.scalar(select(RunState).where(RunState.run_id == run_id).with_for_update())


def _moved(session: Session, run_id: UUID, current: MessageStatus, values: dict[str, Any]) -> bool:
    statement = update(Message).where(Message.id == run_id, Message.status == current).values(**values)
    return cast(CursorResult[Any], session.execute(statement)).rowcount == 1


def _open_count(session: Session, state: RunState) -> int:
    statement = select(func.count()).where(
        ApprovalRequest.run_id == state.run_id,
        ApprovalRequest.pause == state.pause,
        ApprovalRequest.status == ApprovalStatus.PENDING,
    )
    return int(session.scalar(statement) or 0)


def _must_queue(session: Session, state: RunState | None, now: datetime) -> bool:
    """Whether this transaction decided the last open request; true once per pause."""
    session.flush()
    if state is None or state.resume_queued_at is not None or _open_count(session, state):
        return False
    state.resume_queued_at = now
    return True


def _time_out(session: Session, request: ApprovalRequest, now: datetime) -> None:
    """An approval gets the admin's timeout outcome; a question nobody answered is cancelled."""
    status = STATUS_OF[request.on_timeout] if _approves(request) else ApprovalStatus.CANCELLED
    _settle(session, request, status, TIMED_OUT, now, None)


def _end_wait(session: Session, request: ApprovalRequest, now: datetime) -> None:
    _settle(session, request, ApprovalStatus.ANSWERED, WORKFLOW_ENDED, now, None)


def _approves(request: ApprovalRequest) -> bool:
    return request.kind is InputKind.APPROVAL


def _settle(  # noqa: PLR0913 - the columns a decision sets
    session: Session,
    request: ApprovalRequest,
    status: ApprovalStatus,
    decided_by: str,
    now: datetime,
    reason: str | None,
) -> None:
    request.status, request.decided_by, request.decided_at, request.reason = status, decided_by, now, reason
    if request.kind is InputKind.WORKFLOW:
        return
    actor, _, actor_id = decided_by.partition(":")
    approves = _approves(request)
    if decided_by == TIMED_OUT:
        expired = AuditAction.APPROVAL_EXPIRED if approves else AuditAction.INPUT_EXPIRED
        event = _event(request, expired, AuditActor.SYSTEM, None, outcome=status.value)
    else:
        extra = {"reason": reason} if reason else {}
        action = (APPROVAL_ACTION_OF if approves else QUESTION_ACTION_OF)[status]
        event = _event(request, action, AuditActor(actor), actor_id, **extra)
    session.add(event)


def _event(
    request: ApprovalRequest, action: AuditAction, actor: AuditActor, actor_id: str | None, **details: Any
) -> AuditEvent:
    return audit_row(
        NewAuditEvent(
            workspace_id=WorkspaceId(request.workspace_id),
            actor=actor,
            action=action,
            actor_id=actor_id,
            app_id=AppId(request.app_id),
            run_id=request.run_id,
            tool=request.tool,
            arguments=request.arguments,
            arguments_hash=request.arguments_hash,
            details={
                "request_id": str(request.id),
                "call_id": request.call_id,
                "approver": request.approver.value,
                "end_user_id": str(request.end_user_id),
                **_question_details(request),
                **details,
            },
        )
    )


def _question_details(request: ApprovalRequest) -> dict[str, Any]:
    """A question's kind, who asked, and its field names; never what was answered."""
    if _approves(request):
        return {}
    details: dict[str, Any] = {"kind": request.kind.value, "asker": request.asker.value}
    schema = request.request.get("schema")
    if isinstance(schema, dict):
        details["fields"] = sorted(schema.get("properties", {}))
    return details


def _for_admins(workspace_id: WorkspaceId) -> tuple[Any, ...]:
    return (
        ApprovalRequest.workspace_id == workspace_id,
        ApprovalRequest.approver == ToolApprover.ADMIN,
        ApprovalRequest.kind == InputKind.APPROVAL,
    )


def _recent_turns(session: Session, run_ids: set[UUID]) -> dict[UUID, tuple[Turn, ...]]:
    """The last turns of each run's conversation, up to and including the run. UUIDv7 ids are in time order."""
    if not run_ids:
        return {}
    runs = select(Message.id, Message.conversation_id).where(Message.id.in_(run_ids)).subquery()
    place = func.row_number().over(partition_by=runs.c.id, order_by=Message.id.desc()).label("place")
    ranked = (
        select(runs.c.id.label("run_id"), Message.query, Message.answer, place)
        .join(Message, (Message.conversation_id == runs.c.conversation_id) & (Message.id <= runs.c.id))
        .subquery()
    )
    statement = select(ranked).where(ranked.c.place <= RECENT_TURNS).order_by(ranked.c.run_id, ranked.c.place.desc())
    turns: dict[UUID, list[Turn]] = {}
    for run_id, query, answer, _ in session.execute(statement):
        turns.setdefault(run_id, []).append(Turn(query, answer))
    return {run_id: tuple(found) for run_id, found in turns.items()}


def _new_row(run: RunRecord, new: NewApproval, pause: int) -> ApprovalRequest:
    row = ApprovalRequest(
        workspace_id=run.owner.workspace_id,
        app_id=run.owner.app_id,
        run_id=run.run_id,
        conversation_id=run.conversation_id,
        end_user_id=run.owner.end_user_id,
        pause=pause,
        call_id=new.call_id,
        tool=new.tool,
        arguments=dict(new.arguments),
        arguments_hash=new.arguments_hash,
        approver=new.approver,
        on_timeout=new.on_timeout,
        expires_at=new.expires_at,
        label=new.label,
        argument_descriptions=dict(new.descriptions),
        kind=new.kind,
        asker=new.asker,
        message=new.message,
        request=dict(new.request),
        waiting_on=new.waiting_on,
    )
    row.id = new.id
    return row


def _record(row: ApprovalRequest) -> ApprovalRecord:
    return ApprovalRecord(
        id=ApprovalId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        app_id=AppId(row.app_id),
        run_id=RunId(row.run_id),
        conversation_id=ConversationId(row.conversation_id),
        end_user_id=EndUserId(row.end_user_id),
        call_id=row.call_id,
        tool=row.tool,
        arguments=row.arguments,
        arguments_hash=row.arguments_hash,
        approver=row.approver,
        status=row.status,
        expires_at=row.expires_at,
        created_at=row.created_at,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        reason=row.reason,
        label=row.label,
        descriptions=row.argument_descriptions,
        kind=row.kind,
        asker=row.asker,
        message=row.message,
        request=row.request,
        answer=row.answer,
        waiting_on=row.waiting_on,
    )
