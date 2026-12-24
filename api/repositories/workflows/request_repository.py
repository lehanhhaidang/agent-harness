"""SQL implementation of `WorkflowRequests` and the admin side of them (spec P4-05, item 9)."""

from collections.abc import Mapping
from datetime import datetime
from itertools import starmap
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.workflows import WorkflowRequestStatus
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import Workflow, WorkflowRequest, WorkflowRun
from repositories.workspace_access import workspace_open
from services.workflows.answers import MailQuestion
from services.workflows.request_contracts import (
    AlreadyDecidedError,
    OpenRequest,
    RequestNotFoundError,
)
from services.workflows.run_contracts import (
    ASKS_BY_MAIL,
    ASKS_THE_PERSON,
    TERMINAL,
    NewRequest,
    RequestState,
    WorkflowRunId,
)

PENDING = WorkflowRequestStatus.PENDING
TO_ADMINS = WorkflowRequest.kind.not_in({ASKS_THE_PERSON, ASKS_BY_MAIL})
"""Admins neither see nor answer what a workflow asks the person chatting (spec W10-11) or someone by mail
(spec W11-08)."""


class SqlWorkflowRequests:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create(self, workspace_id: WorkspaceId, new: NewRequest) -> UUID:
        row = WorkflowRequest(
            workspace_id=workspace_id,
            run_id=new.run_id,
            node_key=new.node_key,
            kind=new.kind,
            message=new.message,
            details=dict(new.details),
            expires_at=new.expires_at,
            conversation_id=new.conversation_id,
        )
        row.id = new.id
        with self._sessions.begin() as session:
            if session.get(WorkflowRequest, new.id) is None:
                session.add(row)
        return new.id

    def state(self, request_id: UUID) -> RequestState:
        with self._sessions() as session:
            row = session.get(WorkflowRequest, request_id)
            if row is None:
                return RequestState(status="expired", answer=None, decided_by=None)
            return RequestState(status=row.status, answer=row.answer, decided_by=row.decided_by)

    def mail_question(self, request_id: UUID) -> MailQuestion | None:
        with self._sessions() as session:
            row = session.scalar(
                select(WorkflowRequest)
                .join(WorkflowRun, WorkflowRun.id == WorkflowRequest.run_id)
                .where(
                    WorkflowRequest.id == request_id,
                    WorkflowRequest.kind == ASKS_BY_MAIL,
                    (WorkflowRequest.status == WorkflowRequestStatus.ANSWERED) | WorkflowRun.status.not_in(TERMINAL),
                    workspace_open(WorkflowRequest.workspace_id),
                )
            )
            if row is None:
                return None
            return MailQuestion(WorkspaceId(row.workspace_id), row.message, dict(row.details), row.status)

    def open(self, workspace_id: WorkspaceId) -> list[OpenRequest]:
        with self._sessions() as session:
            rows = session.execute(
                select(WorkflowRequest, Workflow.name, Workflow.id)
                .join(WorkflowRun, WorkflowRun.id == WorkflowRequest.run_id)
                .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
                .where(WorkflowRequest.workspace_id == workspace_id, WorkflowRequest.status == PENDING, TO_ADMINS)
                .order_by(WorkflowRequest.created_at)
            ).all()
            return list(starmap(_open, rows))

    def get(self, workspace_id: WorkspaceId, request_id: UUID) -> OpenRequest:
        with self._sessions() as session:
            found = session.execute(
                select(WorkflowRequest, Workflow.name, Workflow.id)
                .join(WorkflowRun, WorkflowRun.id == WorkflowRequest.run_id)
                .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
                .where(WorkflowRequest.workspace_id == workspace_id, WorkflowRequest.id == request_id, TO_ADMINS)
            ).first()
            if found is None:
                raise RequestNotFoundError
            return _open(*found)

    def decide(
        self, workspace_id: WorkspaceId, request_id: UUID, status: str, answer: Mapping[str, Any] | None, by: str
    ) -> None:
        """Conditional write from `pending`; raises `AlreadyDecidedError` when someone decided first."""
        statement = (
            update(WorkflowRequest)
            .where(
                WorkflowRequest.workspace_id == workspace_id,
                WorkflowRequest.id == request_id,
                WorkflowRequest.status == PENDING,
            )
            .values(status=status, answer=None if answer is None else dict(answer), decided_by=by, decided_at=utcnow())
        )
        with self._sessions.begin() as session:
            if cast(CursorResult[Any], session.execute(statement)).rowcount != 1:
                raise AlreadyDecidedError

    def expire_due(self, now: datetime) -> list[UUID]:
        """Pending requests past their time become `expired`; returns them."""
        with self._sessions.begin() as session:
            due = session.scalars(
                select(WorkflowRequest.id)
                .where(WorkflowRequest.status == PENDING, WorkflowRequest.expires_at <= now)
                .with_for_update(skip_locked=True)
            ).all()
            if due:
                session.execute(
                    update(WorkflowRequest)
                    .where(WorkflowRequest.id.in_(due))
                    .values(status="expired", decided_by="timeout", decided_at=now)
                )
            return list(due)


def _open(row: WorkflowRequest, workflow_name: str, workflow_id: UUID) -> OpenRequest:
    return OpenRequest(
        id=row.id,
        workflow_id=workflow_id,
        workflow_name=workflow_name,
        run_id=WorkflowRunId(row.run_id),
        node_key=row.node_key,
        kind=row.kind,
        message=row.message,
        details=dict(row.details),
        status=row.status,
        created_at=row.created_at,
        expires_at=row.expires_at,
    )
