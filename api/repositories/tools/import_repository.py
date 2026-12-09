"""SQL implementation of `ToolImportStore`. Every statement filters by `workspace_id`."""

from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.tools import BodyKind, ParameterLocation, ToolSource
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import ToolImport
from repositories.tool_policy.attachment_repository import detach_source
from repositories.tools.identifiers import claim_identifier
from services.tools.contracts import ToolHints
from services.tools.custom_contracts import (
    NewToolImport,
    Operation,
    ToolImportId,
    ToolImportNotFoundError,
    ToolImportRecord,
    ToolNameTakenError,
)


def operation_json(operation: Operation) -> dict[str, Any]:
    return {
        "operation_id": operation.operation_id,
        "method": operation.method,
        "path": operation.path,
        "description": operation.description,
        "parameters": dict(operation.parameters),
        "locations": {name: location.value for name, location in operation.locations.items()},
        "body": operation.body.value if operation.body else None,
        "hints": {"read_only": operation.hints.read_only, "destructive": operation.hints.destructive},
        "public": operation.public,
        "fingerprint": operation.fingerprint,
    }


def operation_from(data: dict[str, Any]) -> Operation:
    hints = data.get("hints") or {}
    return Operation(
        operation_id=str(data["operation_id"]),
        method=str(data["method"]),
        path=str(data["path"]),
        description=str(data.get("description") or ""),
        parameters=dict(data.get("parameters") or {}),
        locations={str(k): ParameterLocation(v) for k, v in (data.get("locations") or {}).items()},
        body=BodyKind(data["body"]) if data.get("body") else None,
        hints=ToolHints(read_only=bool(hints.get("read_only")), destructive=bool(hints.get("destructive"))),
        public=bool(data.get("public")),
        fingerprint=str(data.get("fingerprint") or ""),
    )


def _record(row: ToolImport) -> ToolImportRecord:
    return ToolImportRecord(
        id=ToolImportId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        source=ToolSource(row.source),
        name=row.name,
        identifier=row.identifier,
        document=row.document,
        server_url=row.server_url,
        operations=tuple(operation_from(o) for o in row.operations),
        encrypted_auth=row.encrypted_auth,
        http_form=row.http_form,
    )


class SqlToolImportStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[ToolImportRecord]:
        statement = select(ToolImport).where(ToolImport.workspace_id == workspace_id).order_by(ToolImport.identifier)
        with self._sessions() as session:
            return [_record(row) for row in session.scalars(statement)]

    def get(self, workspace_id: WorkspaceId, import_id: ToolImportId) -> ToolImportRecord:
        with self._sessions() as session:
            return _record(self._row(session, workspace_id, import_id))

    def create(self, workspace_id: WorkspaceId, new: NewToolImport) -> ToolImportRecord:
        row = ToolImport(
            workspace_id=workspace_id,
            source=new.source.value,
            name=new.name,
            identifier=new.identifier,
            document=new.document,
            server_url=new.server_url,
            operations=[operation_json(o) for o in new.operations],
            http_form=dict(new.http_form) if new.http_form is not None else None,
            encrypted_auth=new.encrypted_auth,
        )
        row.id = new.id
        try:
            with self._sessions.begin() as session:
                claim_identifier(session, workspace_id, new.identifier)
                session.add(row)
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise ToolNameTakenError from error

    def replace(self, workspace_id: WorkspaceId, import_id: ToolImportId, new: NewToolImport) -> ToolImportRecord:
        try:
            with self._sessions.begin() as session:
                claim_identifier(session, workspace_id, new.identifier, other_than=import_id)
                row = self._row(session, workspace_id, import_id)
                row.name = new.name
                row.identifier = new.identifier
                row.document = new.document
                row.server_url = new.server_url
                row.operations = [operation_json(o) for o in new.operations]
                row.http_form = dict(new.http_form) if new.http_form is not None else None
                row.encrypted_auth = new.encrypted_auth
                row.updated_at = utcnow()
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise ToolNameTakenError from error

    def delete(self, workspace_id: WorkspaceId, import_id: ToolImportId) -> None:
        with self._sessions.begin() as session:
            for source in (ToolSource.OPENAPI, ToolSource.HTTP):
                detach_source(session, workspace_id, source, import_id)
            session.execute(
                delete(ToolImport).where(ToolImport.workspace_id == workspace_id, ToolImport.id == UUID(str(import_id)))
            )

    @staticmethod
    def _row(session: Session, workspace_id: WorkspaceId, import_id: ToolImportId) -> ToolImport:
        row = session.scalar(
            select(ToolImport).where(ToolImport.workspace_id == workspace_id, ToolImport.id == import_id)
        )
        if row is None:
            raise ToolImportNotFoundError
        return row
