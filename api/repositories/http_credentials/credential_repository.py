"""SQL implementation of `HttpCredentialStore`. Every statement filters by `workspace_id`."""

from collections.abc import Iterator
from contextlib import suppress
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import HttpCredential, Workflow, WorkflowVersion
from services.http_credentials.contracts import (
    HttpCredentialChange,
    HttpCredentialId,
    HttpCredentialLimitError,
    HttpCredentialNameTakenError,
    HttpCredentialNotFoundError,
    HttpCredentialRecord,
    NewHttpCredential,
    WorkflowUse,
)


def _record(row: HttpCredential) -> HttpCredentialRecord:
    return HttpCredentialRecord(
        id=HttpCredentialId(row.id),
        name=row.name,
        kind=row.kind,
        allowed_hosts=tuple(row.allowed_hosts),
        encrypted_values=row.encrypted_values,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlHttpCredentialStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[HttpCredentialRecord]:
        statement = (
            select(HttpCredential)
            .where(HttpCredential.workspace_id == workspace_id)
            .order_by(HttpCredential.created_at, HttpCredential.id)
        )
        with self._sessions() as session:
            return [_record(row) for row in session.scalars(statement)]

    def get(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> HttpCredentialRecord:
        with self._sessions() as session:
            return _record(_load(session, workspace_id, credential_id))

    def create(
        self, workspace_id: WorkspaceId, new: NewHttpCredential, *, max_per_workspace: int
    ) -> HttpCredentialRecord:
        count = select(func.count()).select_from(HttpCredential).where(HttpCredential.workspace_id == workspace_id)
        try:
            with self._sessions.begin() as session:
                if (session.scalar(count) or 0) >= max_per_workspace:
                    raise HttpCredentialLimitError
                row = HttpCredential(
                    workspace_id=workspace_id,
                    name=new.name,
                    kind=new.kind,
                    allowed_hosts=[*new.allowed_hosts],
                    encrypted_values=new.encrypted_values,
                )
                row.id = new.id
                session.add(row)
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise HttpCredentialNameTakenError from error

    def update(
        self, workspace_id: WorkspaceId, credential_id: HttpCredentialId, change: HttpCredentialChange
    ) -> HttpCredentialRecord:
        try:
            with self._sessions.begin() as session:
                row = _load(session, workspace_id, credential_id)
                row.name = change.name
                row.allowed_hosts = [*change.allowed_hosts]
                row.encrypted_values = change.encrypted_values
                row.updated_at = utcnow()
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise HttpCredentialNameTakenError from error

    def delete(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(HttpCredential).where(
                    HttpCredential.workspace_id == workspace_id, HttpCredential.id == credential_id
                )
            )

    def uses(self, workspace_id: WorkspaceId) -> dict[HttpCredentialId, tuple[WorkflowUse, ...]]:
        statement = (
            select(Workflow.id, Workflow.name, Workflow.draft, WorkflowVersion.graph)
            .outerjoin(
                WorkflowVersion,
                and_(
                    WorkflowVersion.workspace_id == Workflow.workspace_id,
                    WorkflowVersion.workflow_id == Workflow.id,
                    WorkflowVersion.version == Workflow.published_version,
                ),
            )
            .where(Workflow.workspace_id == workspace_id)
            .order_by(Workflow.name)
        )
        used: dict[HttpCredentialId, tuple[WorkflowUse, ...]] = {}
        with self._sessions() as session:
            for workflow_id, name, draft, live in session.execute(statement):
                for credential_id in {*_credentials(draft), *_credentials(live)}:
                    used[credential_id] = (*used.get(credential_id, ()), WorkflowUse(workflow_id, name))
        return used


def _load(session: Session, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> HttpCredential:
    row = session.scalar(
        select(HttpCredential).where(HttpCredential.workspace_id == workspace_id, HttpCredential.id == credential_id)
    )
    if row is None:
        raise HttpCredentialNotFoundError
    return row


def _credentials(value: Any) -> Iterator[HttpCredentialId]:
    """Every `credential_id` in a graph, whatever step holds it."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "credential_id":
                with suppress(ValueError):
                    yield HttpCredentialId(UUID(str(child)))
            else:
                yield from _credentials(child)
    elif isinstance(value, list):
        for child in value:
            yield from _credentials(child)
