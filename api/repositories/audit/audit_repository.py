"""SQL implementation of `AuditLog` and `AuditReader`. Append-only: rows are inserted and read, nothing else."""

from typing import Any

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import AppId, WorkspaceId
from models import AuditEvent
from services.audit.contracts import AuditEntry, AuditEventId, AuditFilter, NewAuditEvent


def audit_row(event: NewAuditEvent) -> AuditEvent:
    """For repositories that record an event in the transaction of the change it describes."""
    return AuditEvent(
        workspace_id=event.workspace_id,
        actor=event.actor,
        action=event.action,
        actor_id=event.actor_id,
        app_id=event.app_id,
        run_id=event.run_id,
        tool=event.tool,
        arguments=None if event.arguments is None else dict(event.arguments),
        arguments_hash=event.arguments_hash,
        error_code=event.error_code,
        details=dict(event.details),
    )


class SqlAuditLog:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def record(self, event: NewAuditEvent) -> None:
        with self._sessions.begin() as session:
            session.add(audit_row(event))

    def search(self, workspace_id: WorkspaceId, wanted: AuditFilter, limit: int) -> list[AuditEntry]:
        order = (AuditEvent.created_at, AuditEvent.id)
        statement = (
            select(AuditEvent)
            .where(AuditEvent.workspace_id == workspace_id, *_conditions(wanted))
            .order_by(*(column.desc() for column in order))
            .limit(limit)
        )
        if wanted.before is not None:
            last = select(*order).where(AuditEvent.workspace_id == workspace_id, AuditEvent.id == wanted.before)
            statement = statement.where(tuple_(*order) < last.scalar_subquery())
        with self._sessions() as session:
            return [_entry(row) for row in session.scalars(statement)]


def _conditions(wanted: AuditFilter) -> list[Any]:
    exact = (
        (AuditEvent.app_id, wanted.app_id),
        (AuditEvent.run_id, wanted.run_id),
        (AuditEvent.tool, wanted.tool),
        (AuditEvent.actor, wanted.actor),
        (AuditEvent.actor_id, wanted.actor_id),
        (AuditEvent.action, wanted.action),
    )
    found: list[Any] = [column == value for column, value in exact if value is not None]
    if wanted.since is not None:
        found.append(AuditEvent.created_at >= wanted.since)
    if wanted.until is not None:
        found.append(AuditEvent.created_at < wanted.until)
    return found


def _entry(row: AuditEvent) -> AuditEntry:
    event = NewAuditEvent(
        workspace_id=WorkspaceId(row.workspace_id),
        actor=row.actor,
        action=row.action,
        actor_id=row.actor_id,
        app_id=AppId(row.app_id) if row.app_id else None,
        run_id=row.run_id,
        tool=row.tool,
        arguments=row.arguments,
        arguments_hash=row.arguments_hash,
        error_code=row.error_code,
        details=row.details,
    )
    return AuditEntry(AuditEventId(row.id), row.created_at, event)
