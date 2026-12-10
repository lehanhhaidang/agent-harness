"""SQL implementation of `ApprovalStore`.

Lock order in every transaction: the run's `run_states` row, then its message, then its requests. Every change of a
request locks the state row first, so "was that the last open request?" has one answer.
"""

import builtins
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.approvals import ApprovalDecision, ApprovalStatus
from enums.audit import AuditAction, AuditActor
from enums.chat import MessageStatus
from enums.tool_policy import ToolApprover
from libs.caller import AppId, EndUserId, WorkspaceId
from models import App, ApprovalRequest, AuditEvent, EndUser, Message, RunState
from repositories.audit.audit_repository import audit_row
from repositories.chat.chat_repository import outcome_values, run_record
from services.approvals.contracts import (
    TIMED_OUT,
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

RECENT_TURNS = 3
STATUS_OF = {ApprovalDecision.APPROVE: ApprovalStatus.APPROVED, ApprovalDecision.REJECT: ApprovalStatus.REJECTED}
ACTION_OF = {
    ApprovalStatus.APPROVED: AuditAction.APPROVAL_APPROVED,
    ApprovalStatus.REJECTED: AuditAction.APPROVAL_REJECTED,
    ApprovalStatus.CANCELLED: AuditAction.APPROVAL_CANCELLED,
}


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
                session.add(_event(row, AuditAction.APPROVAL_REQUESTED, AuditActor.MODEL, None))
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

    def list(
        self, workspace_id: WorkspaceId, statuses: frozenset[ApprovalStatus], limit: int
    ) -> tuple[ApprovalView, ...]:
        order = (
            (ApprovalRequest.created_at.asc(), ApprovalRequest.id.asc())
            if ApprovalStatus.PENDING in statuses
            else (ApprovalRequest.decided_at.desc(), ApprovalRequest.id.desc())
        )
        statement = (
            select(ApprovalRequest, App.name, Message.role, Message.variables, EndUser.subject)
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
                    role=role,
                    user_name=variables.get("user.name"),
                    user_subject=subject,
                    recent=recent.get(request.run_id, ()),
                )
                for request, app_name, role, variables, subject in rows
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
            found = session.execute(select(ApprovalRequest.run_id, ApprovalRequest.approver).where(*mine)).first()
            if found is None:
                raise ApprovalNotFoundError
            run_id, approver = found
            if approver is not deciding.approver:
                raise NotApproverError
            state = _locked_state(session, run_id)
            request = session.get(ApprovalRequest, request_id, with_for_update=True)
            if request is None:
                raise ApprovalNotFoundError
            if request.status is not ApprovalStatus.PENDING:
                return Settled(_record(request), applied=False, resume=False)
            applied = now < request.expires_at
            if applied:
                _settle(session, request, STATUS_OF[deciding.decision], deciding.decided_by, now, deciding.reason)
            else:
                _time_out(session, request, now)
            return Settled(_record(request), applied=applied, resume=_must_queue(session, state, now))

    def expire(self, now: datetime, limit: int) -> builtins.list[RunId]:
        overdue = (
            select(ApprovalRequest.run_id)
            .where(ApprovalRequest.status == ApprovalStatus.PENDING, ApprovalRequest.expires_at <= now)
            .distinct()
            .limit(limit)
        )
        with self._sessions() as session:
            run_ids = session.scalars(overdue).all()
        return [RunId(run_id) for run_id in run_ids if self._expire_run(run_id, now)]

    def lost_resumes(self, before: datetime, now: datetime) -> builtins.list[RunId]:
        with self._sessions.begin() as session:
            statement = (
                update(RunState)
                .where(RunState.resume_queued_at < before)
                .values(resume_queued_at=now)
                .returning(RunState.run_id)
            )
            return [RunId(run_id) for run_id in session.scalars(statement)]

    def _expire_run(self, run_id: UUID, now: datetime) -> bool:
        """One transaction per run, so one that fails does not hold up the others. True when it must be queued."""
        with self._sessions.begin() as session:
            state = _locked_state(session, run_id)
            due = (
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.run_id == run_id,
                    ApprovalRequest.status == ApprovalStatus.PENDING,
                    ApprovalRequest.expires_at <= now,
                )
                .with_for_update()
            )
            requests = session.scalars(due).all()
            for request in requests:
                _time_out(session, request, now)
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
    _settle(session, request, STATUS_OF[request.on_timeout], TIMED_OUT, now, None)


def _settle(  # noqa: PLR0913 - the columns a decision sets
    session: Session,
    request: ApprovalRequest,
    status: ApprovalStatus,
    decided_by: str,
    now: datetime,
    reason: str | None,
) -> None:
    request.status, request.decided_by, request.decided_at, request.reason = status, decided_by, now, reason
    kind, _, actor_id = decided_by.partition(":")
    if decided_by == TIMED_OUT:
        event = _event(request, AuditAction.APPROVAL_EXPIRED, AuditActor.SYSTEM, None, outcome=status.value)
    else:
        extra = {"reason": reason} if reason else {}
        event = _event(request, ACTION_OF[status], AuditActor(kind), actor_id, **extra)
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
                **details,
            },
        )
    )


def _for_admins(workspace_id: WorkspaceId) -> tuple[Any, ...]:
    return (ApprovalRequest.workspace_id == workspace_id, ApprovalRequest.approver == ToolApprover.ADMIN)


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
    )
