"""SQL implementation of `McpServerStore`. Every statement filters by `workspace_id`.

Changes to a server's tools lock the server row first, so a run's pin check and an admin's approval never
overwrite each other.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.mcp import McpServerStatus, McpToolStatus
from enums.tools import ToolSource
from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from models import McpServer, McpTool
from repositories.tool_policy.attachment_repository import detach_source
from repositories.tools.identifiers import claim_identifier
from services.mcp.contracts import (
    McpApproval,
    McpServerChange,
    McpServerExistsError,
    McpServerId,
    McpServerLimitError,
    McpServerNotFoundError,
    McpServerRecord,
    McpToolRecord,
    NewMcpServer,
)
from services.mcp.review import after_approval, after_listing


class SqlMcpServerStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[McpServerRecord]:
        servers = select(McpServer).where(McpServer.workspace_id == workspace_id).order_by(McpServer.identifier)
        tools = select(McpTool).where(McpTool.workspace_id == workspace_id).order_by(McpTool.name)
        with self._sessions() as session:
            by_server: dict[object, list[McpTool]] = {}
            for tool in session.scalars(tools):
                by_server.setdefault(tool.server_id, []).append(tool)
            return [_record(row, by_server.get(row.id, [])) for row in session.scalars(servers)]

    def get(self, workspace_id: WorkspaceId, server_id: McpServerId) -> McpServerRecord:
        with self._sessions() as session:
            return _loaded(session, _row(session, workspace_id, server_id))

    def create(self, workspace_id: WorkspaceId, new: NewMcpServer, max_servers: int) -> McpServerRecord:
        try:
            with self._sessions.begin() as session:
                claim_identifier(session, workspace_id, new.identifier)
                mine = McpServer.workspace_id == workspace_id
                if session.scalar(select(McpServer.id).where(mine, McpServer.url_hash == new.url_hash)) is not None:
                    raise McpServerExistsError
                if (session.scalar(select(func.count()).select_from(McpServer).where(mine)) or 0) >= max_servers:
                    raise McpServerLimitError
                row = McpServer(
                    workspace_id=workspace_id,
                    name=new.name,
                    identifier=new.identifier,
                    url_hash=new.url_hash,
                    encrypted_connection=new.encrypted_connection,
                    auth=new.auth,
                    grant=new.grant,
                    timeout_seconds=new.timeout_seconds,
                    status=new.status,
                )
                row.id = new.id
                session.add(row)
                session.flush()
                _save_tools(session, row, new.tools)
                return _loaded(session, row)
        except IntegrityError as error:
            raise McpServerExistsError from error

    def update(self, workspace_id: WorkspaceId, server_id: McpServerId, change: McpServerChange) -> McpServerRecord:
        try:
            with self._sessions.begin() as session:
                row = _row(session, workspace_id, server_id, lock=True)
                for field in ("name", "timeout_seconds", "encrypted_connection", "url_hash", "status"):
                    value = getattr(change, field)
                    if value is not None:
                        setattr(row, field, value)
                row.updated_at = utcnow()
                if change.forget_tools:
                    session.execute(delete(McpTool).where(McpTool.server_id == row.id))
                session.flush()
                return _loaded(session, row)
        except IntegrityError as error:
            raise McpServerExistsError from error

    def apply_listing(
        self, workspace_id: WorkspaceId, server_id: McpServerId, definitions: Sequence[Mapping[str, Any]]
    ) -> McpServerRecord:
        with self._sessions.begin() as session:
            row = _row(session, workspace_id, server_id, lock=True)
            _save_tools(session, row, after_listing(_loaded(session, row).tools, definitions))
            return _loaded(session, row)

    def approve(
        self,
        workspace_id: WorkspaceId,
        server_id: McpServerId,
        approvals: Sequence[McpApproval],
        approved_by: AccountId,
    ) -> McpServerRecord:
        with self._sessions.begin() as session:
            row = _row(session, workspace_id, server_id, lock=True)
            current = _loaded(session, row).tools
            _save_tools(session, row, after_approval(current, approvals, approved_by, utcnow()))
            if row.status is McpServerStatus.PENDING_REVIEW:
                row.status = McpServerStatus.ACTIVE
            session.flush()
            return _loaded(session, row)

    def record_run(self, workspace_id: WorkspaceId, server_id: McpServerId, ok: bool, unreachable_after: int) -> None:
        with self._sessions.begin() as session:
            row = _row(session, workspace_id, server_id, lock=True)
            row.failed_runs = 0 if ok else row.failed_runs + 1
            if ok and row.status is McpServerStatus.UNREACHABLE:
                approved = select(McpTool.id).where(
                    McpTool.server_id == row.id, McpTool.status == McpToolStatus.APPROVED
                )
                reviewed = session.scalar(approved.limit(1)) is not None
                row.status = McpServerStatus.ACTIVE if reviewed else McpServerStatus.PENDING_REVIEW
            elif not ok and row.failed_runs >= unreachable_after and row.status is not McpServerStatus.NEEDS_AUTH:
                row.status = McpServerStatus.UNREACHABLE

    def delete(self, workspace_id: WorkspaceId, server_id: McpServerId) -> None:
        with self._sessions.begin() as session:
            detach_source(session, workspace_id, ToolSource.MCP, server_id)
            session.execute(delete(McpServer).where(McpServer.workspace_id == workspace_id, McpServer.id == server_id))


def _row(session: Session, workspace_id: WorkspaceId, server_id: McpServerId, *, lock: bool = False) -> McpServer:
    statement = select(McpServer).where(McpServer.workspace_id == workspace_id, McpServer.id == server_id)
    row = session.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise McpServerNotFoundError
    return row


def _loaded(session: Session, row: McpServer) -> McpServerRecord:
    tools = session.scalars(select(McpTool).where(McpTool.server_id == row.id).order_by(McpTool.name))
    return _record(row, list(tools))


def _save_tools(session: Session, server: McpServer, tools: Sequence[McpToolRecord]) -> None:
    stored = {t.name: t for t in session.scalars(select(McpTool).where(McpTool.server_id == server.id))}
    for tool in tools:
        row = stored.get(tool.name)
        if row is None:
            row = McpTool(
                workspace_id=server.workspace_id,
                server_id=server.id,
                name=tool.name,
                definition=dict(tool.definition),
                definition_hash=tool.definition_hash,
                status=tool.status,
            )
            session.add(row)
        row.definition = dict(tool.definition)
        row.definition_hash = tool.definition_hash
        row.status = tool.status
        row.approved_definition = dict(tool.approved_definition) if tool.approved_definition is not None else None
        row.approved_hash = tool.approved_hash
        row.approved_by = tool.approved_by
        row.approved_at = tool.approved_at
        row.updated_at = utcnow()
    session.flush()


def _record(row: McpServer, tools: Sequence[McpTool]) -> McpServerRecord:
    return McpServerRecord(
        id=McpServerId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        name=row.name,
        identifier=row.identifier,
        auth=row.auth,
        grant=row.grant,
        timeout_seconds=row.timeout_seconds,
        status=row.status,
        failed_runs=row.failed_runs,
        encrypted_connection=row.encrypted_connection,
        tools=tuple(
            McpToolRecord(
                name=t.name,
                definition=t.definition,
                definition_hash=t.definition_hash,
                status=t.status,
                approved_definition=t.approved_definition,
                approved_hash=t.approved_hash,
                approved_by=AccountId(t.approved_by) if t.approved_by else None,
                approved_at=t.approved_at,
            )
            for t in tools
        ),
    )
