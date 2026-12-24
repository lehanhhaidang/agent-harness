"""SQL persistence for typed workspace tables, file metadata, and cross-run claims."""

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from operator import gt
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.workflows.collections import matches_type
from domain.workflows.marks import Mark, mark_text, read_mark
from domain.workflows.resource_nodes import Operation, Table, TableSchema
from domain.workflows.rows import token
from enums.workflows import Keep, NodeType, RunTrigger
from libs.caller import WorkspaceId
from models import (
    Workflow,
    WorkflowClaim,
    WorkflowFile,
    WorkflowMark,
    WorkflowRun,
    WorkflowTable,
    WorkflowTableRow,
    WorkflowVersion,
)
from repositories.quotas.quota_repository import require_room
from repositories.workflows.run_repository import OPEN
from services.workflows.resources import ClaimInfo, FileRef, MarkInfo, TableInfo
from services.workflows.run_contracts import NodeFailedError, WorkflowRunId

RENEW_MARGIN = timedelta(days=1)
"""A file in use is renewed once it lost this much of its time, so not on every tick."""


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, allow_nan=False).encode()).hexdigest()


def _info(table: WorkflowTable) -> TableInfo:
    return TableInfo(id=table.id, schema_version=table.schema_version, **table.definition)


def _row(record: WorkflowTableRow, status: str) -> dict[str, Any]:
    return {**record.data, "_status": status, "_revision": record.revision, "_row_id": str(record.id)}


def _check(schema: TableInfo, data: dict[str, Any]) -> None:
    for key, value in data.items():
        if key not in schema.columns or not matches_type(value, schema.columns[key]):
            raise NodeFailedError("invalid_column", f"Invalid column or type: {key}")


def _write(
    session: Session, schema: TableInfo, workspace: WorkspaceId, op: Operation, row: dict[str, Any]
) -> dict[str, Any]:
    data = {k: v for k, v in row.items() if k not in {"_status", "_revision", "_row_id"}}
    _check(schema, data)
    if data.get(schema.key) in (None, ""):
        raise NodeFailedError("key_required")
    business_key = _digest(token(data[schema.key]))
    current = session.scalar(
        select(WorkflowTableRow)
        .where(
            WorkflowTableRow.workspace_id == workspace,
            WorkflowTableRow.table_id == schema.id,
            WorkflowTableRow.business_key == business_key,
        )
        .with_for_update()
    )
    if current is None:
        if op not in (Operation.INSERT, Operation.UPSERT) or "_revision" in row:
            raise NodeFailedError("row_conflict")
        created = WorkflowTableRow(workspace_id=workspace, table_id=schema.id, business_key=business_key, data=data)
        session.add(created)
        session.flush()
        return _row(created, "inserted")
    revision = row.get("_revision")
    if (
        op == Operation.INSERT
        or (revision is not None or op != Operation.UPSERT)
        and (type(revision) is not int or current.revision != revision)
    ):
        raise NodeFailedError("row_conflict")
    if op == Operation.DELETE:
        session.delete(current)
        return _row(current, "deleted")
    updated = {**current.data, **data}
    if updated == current.data:
        return _row(current, "unchanged")
    current.revision += 1
    current.data = updated
    return _row(current, "updated")


def _search(session: Session, ws: WorkspaceId, schema: TableInfo, settings: Table) -> list[dict[str, Any]]:
    _check(schema, settings.where)
    statement = (
        select(WorkflowTableRow)
        .where(WorkflowTableRow.workspace_id == ws, WorkflowTableRow.table_id == schema.id)
        .order_by(WorkflowTableRow.created_at, WorkflowTableRow.id)
    )
    results = []
    skip = settings.offset
    for row in session.scalars(statement.execution_options(yield_per=settings.limit)):
        if not settings.where.items() <= row.data.items():
            continue
        if skip:
            skip -= 1
            continue
        results.append(_row(row, "found"))
        if len(results) == settings.limit:
            break
    return results


class SqlResourceStore:
    """Lock one table per write batch. Unique constraints serialize initial inserts and cross-worker claims."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def add_file(self, ws: WorkspaceId, run: WorkflowRunId | None, ref: FileRef) -> None:
        with self.sessions.begin() as session:
            require_room(session, ws, storage_bytes=ref.size)
            row = WorkflowFile(
                workspace_id=ws, run_id=run, filename=ref.name, mime=ref.mime, size=ref.size, expires_at=ref.expires_at
            )
            row.id = ref.file_id
            session.add(row)

    def renew_used_files(self, until: datetime) -> None:
        uploads = select(WorkflowFile.workspace_id, WorkflowFile.id).where(
            WorkflowFile.run_id.is_(None), WorkflowFile.expires_at < until - RENEW_MARGIN
        )
        graphs = select(Workflow.workspace_id, Workflow.draft, WorkflowVersion.graph).outerjoin(
            WorkflowVersion,
            and_(WorkflowVersion.workflow_id == Workflow.id, WorkflowVersion.version == Workflow.published_version),
        )
        with self.sessions.begin() as session:
            due = {(ws, key) for ws, key in session.execute(uploads)}
            if not due:
                return
            used: set[tuple[UUID, UUID]] = set()
            for ws, draft, published in session.execute(graphs.where(Workflow.workspace_id.in_({ws for ws, _ in due}))):
                used |= {(ws, key) for key in _extracted_files(draft) | _extracted_files(published)}
            renewed = {key for _, key in due & used}
            if renewed:
                session.execute(update(WorkflowFile).where(WorkflowFile.id.in_(renewed)).values(expires_at=until))

    def expired_files(self, now: datetime) -> list[tuple[WorkspaceId, UUID]]:
        with self.sessions() as session:
            statement = select(WorkflowFile.workspace_id, WorkflowFile.id).where(WorkflowFile.expires_at <= now)
            return [(WorkspaceId(ws), key) for ws, key in session.execute(statement)]

    def forget_file(self, ws: WorkspaceId, key: UUID) -> None:
        with self.sessions.begin() as session:
            session.execute(delete(WorkflowFile).where(WorkflowFile.workspace_id == ws, WorkflowFile.id == key))

    def file(self, ws: WorkspaceId, key: UUID) -> FileRef:
        with self.sessions() as session:
            row = session.scalar(select(WorkflowFile).where(WorkflowFile.workspace_id == ws, WorkflowFile.id == key))
            if row is None:
                raise NodeFailedError("file_missing")
            return FileRef(file_id=row.id, name=row.filename, mime=row.mime, size=row.size, expires_at=row.expires_at)

    def create(self, ws: WorkspaceId, schema: TableSchema) -> TableInfo:
        try:
            with self.sessions.begin() as session:
                table = WorkflowTable(workspace_id=ws, name=schema.name, definition=schema.model_dump(mode="json"))
                session.add(table)
                session.flush()
                return _info(table)
        except IntegrityError as error:
            raise NodeFailedError("table_conflict") from error

    def tables(self, ws: WorkspaceId) -> list[TableInfo]:
        with self.sessions() as session:
            return [
                _info(t)
                for t in session.scalars(
                    select(WorkflowTable).where(WorkflowTable.workspace_id == ws).order_by(WorkflowTable.name)
                )
            ]

    def rows(self, ws: WorkspaceId, settings: Table, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self.sessions.begin() as session:
            table = session.scalar(
                select(WorkflowTable)
                .where(WorkflowTable.workspace_id == ws, WorkflowTable.id == settings.table_id)
                .with_for_update()
            )
            if table is None:
                raise NodeFailedError("table_missing")
            if settings.schema_version != table.schema_version:
                raise NodeFailedError("schema_changed")
            schema = _info(table)
            if settings.operation == Operation.SEARCH:
                return _search(session, ws, schema, settings)
            return [_write(session, schema, ws, settings.operation, row) for row in rows]

    def claim(self, ws: WorkspaceId, run: WorkflowRunId, node: str, key: str) -> bool:
        """Whether this run may process `key`. A key the same run already holds is still its own, so a step that
        runs again after a crash keeps its items; the caller must not claim one key twice in one execution."""
        try:
            with self.sessions.begin() as session:
                owner = _owner(session, ws, run)
                if owner.trigger == RunTrigger.TEST:
                    return True
                digest = _digest([node, key])
                earlier = session.scalar(
                    select(WorkflowClaim).where(
                        WorkflowClaim.workspace_id == ws,
                        WorkflowClaim.workflow_id == owner.workflow_id,
                        WorkflowClaim.digest == digest,
                    )
                )
                if earlier is not None:
                    return earlier.run_id == run and earlier.state == "pending"
                claim = WorkflowClaim(
                    workspace_id=ws, workflow_id=owner.workflow_id, node=node, digest=digest, run_id=run
                )
                session.add(claim)
                session.flush()
                return True
        except IntegrityError as error:
            # Only the workflow/key constraint means another worker already owns this item.
            diagnostics = getattr(error.orig, "diag", None)
            if getattr(diagnostics, "constraint_name", None) == "uq_workflow_claims_workflow_id_digest":
                return False
            raise

    def claims(self, ws: WorkspaceId, workflow: UUID) -> list[ClaimInfo]:
        with self.sessions() as session:
            return [
                ClaimInfo(id=c.id, node=c.node, state=c.state, run_id=c.run_id)
                for c in session.scalars(
                    select(WorkflowClaim).where(WorkflowClaim.workspace_id == ws, WorkflowClaim.workflow_id == workflow)
                )
            ]

    def release(self, ws: WorkspaceId, workflow: UUID, claim: UUID) -> None:
        with self.sessions.begin() as session:
            session.execute(
                delete(WorkflowClaim).where(
                    WorkflowClaim.workspace_id == ws,
                    WorkflowClaim.workflow_id == workflow,
                    WorkflowClaim.id == claim,
                    WorkflowClaim.state != "pending",
                )
            )

    def newer(self, ws: WorkspaceId, run: WorkflowRunId, node: str, mode: Keep, marks: Sequence[Mark]) -> list[bool]:
        try:
            with self.sessions.begin() as session:
                owner = _owner(session, ws, run)
                if owner.trigger == RunTrigger.TEST or not marks:
                    return [True] * len(marks)
                row = _mark(session, ws, owner.workflow_id, node)
                if row is None:
                    row = WorkflowMark(workspace_id=ws, workflow_id=owner.workflow_id, node=node, mode=mode)
                    session.add(row)
                held = _held(session, row, run)
                if row.mode != mode:
                    if row.value or held:
                        raise NodeFailedError("mark_mode_changed")
                    row.mode = mode
                floor = read_mark(mode, row.value) if row.value else None
                fresh = [floor is None or gt(mark, floor) for mark in marks]
                if any(fresh):
                    if held:
                        raise NodeFailedError("mark_busy")
                    tops = [*marks, *([read_mark(mode, row.pending_value)] if row.pending_value else [])]
                    row.pending_value, row.pending_run_id = mark_text(max(tops)), run
                session.flush()
                return fresh
        except IntegrityError as error:
            # Another run created the row first.
            raise NodeFailedError("mark_busy") from error

    def marks(self, ws: WorkspaceId, workflow: UUID) -> list[MarkInfo]:
        with self.sessions() as session:
            rows = session.scalars(
                select(WorkflowMark).where(WorkflowMark.workspace_id == ws, WorkflowMark.workflow_id == workflow)
            )
            return [MarkInfo(node=row.node, mode=Keep(row.mode), value=row.value) for row in rows]

    def forget_mark(self, ws: WorkspaceId, workflow: UUID, node: str) -> None:
        with self.sessions.begin() as session:
            row = _mark(session, ws, workflow, node)
            if row is None:
                return
            if _held(session, row, None):
                raise NodeFailedError("mark_busy")
            session.delete(row)


def _owner(session: Session, ws: WorkspaceId, run: WorkflowRunId) -> WorkflowRun:
    owner = session.scalar(select(WorkflowRun).where(WorkflowRun.workspace_id == ws, WorkflowRun.id == run))
    if owner is None:
        raise NodeFailedError("run_missing")
    return owner


def _mark(session: Session, ws: WorkspaceId, workflow: UUID, node: str) -> WorkflowMark | None:
    return session.scalar(
        select(WorkflowMark)
        .where(WorkflowMark.workspace_id == ws, WorkflowMark.workflow_id == workflow, WorkflowMark.node == node)
        .with_for_update()
    )


def _held(session: Session, row: WorkflowMark, run: WorkflowRunId | None) -> bool:
    """Whether another run that is still open is about to raise the mark. One that ended without saying so may have
    acted, so its mark is taken over."""
    if row.pending_run_id is None or row.pending_run_id == run:
        return False
    status = session.scalar(select(WorkflowRun.status).where(WorkflowRun.id == row.pending_run_id))
    if status in OPEN:
        return True
    row.value, row.pending_value, row.pending_run_id = row.pending_value, None, None
    return False


def _extracted_files(graph: Any) -> set[UUID]:
    """Uploaded files the graph's Extract from file steps read, inside containers too."""
    found: set[UUID] = set()
    for node in graph.get("nodes", []) if isinstance(graph, dict) else []:
        if not isinstance(node, dict) or node.get("type") != NodeType.EXTRACT_FROM_FILE:
            continue
        try:
            found.add(UUID(str((node.get("settings") or {}).get("file_id"))))
        except ValueError:
            continue
    return found
