"""SQL implementation of `ToolPolicyStore`. Every statement filters by `workspace_id`."""

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.tools.policy import ApprovalCondition, ApprovalRule, RoleMode
from enums.tool_policy import RuleMatch, RuleOperator
from enums.tools import ToolSource
from libs.caller import AppId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, AppToolAttachment, AppToolRoleMode, Deployment
from services.apps.contracts import AppNotFoundError
from services.tool_policy.contracts import (
    AppRoleInfo,
    AppToolLimitError,
    AttachedTool,
    AttachmentId,
    ToolAlreadyAttachedError,
    ToolNotAttachedError,
    ToolUse,
)


class SqlToolPolicyStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def roles(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AppRoleInfo, ...]:
        anonymous_roles = select(Deployment.anonymous_role_id).where(
            Deployment.workspace_id == workspace_id,
            Deployment.app_id == app_id,
            Deployment.anonymous_role_id.is_not(None),
        )
        app_roles = (
            select(AppRole)
            .where(AppRole.workspace_id == workspace_id, AppRole.app_id == app_id)
            .order_by(AppRole.created_at)
        )
        with self._sessions() as session:
            _require_app(session, workspace_id, app_id)
            anonymous = set(session.scalars(anonymous_roles))
            return tuple(AppRoleInfo(RoleId(r.id), r.name, r.id in anonymous) for r in session.scalars(app_roles))

    def list(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AttachedTool, ...]:
        mine = (AppToolAttachment.workspace_id == workspace_id, AppToolAttachment.app_id == app_id)
        with self._sessions() as session:
            rows = session.scalars(select(AppToolAttachment).where(*mine).order_by(AppToolAttachment.tool)).all()
            return tuple(_record(session, row) for row in rows)

    def uses(self, workspace_id: WorkspaceId) -> tuple[ToolUse, ...]:
        statement = (
            select(AppToolAttachment, App.name)
            .join(App, App.id == AppToolAttachment.app_id)
            .where(AppToolAttachment.workspace_id == workspace_id, App.managed.is_(None))
            .order_by(App.name, AppToolAttachment.tool)
        )
        with self._sessions() as session:
            return tuple(
                ToolUse(row.tool, row.source, row.source_id, AppId(row.app_id), name)
                for row, name in session.execute(statement)
            )

    def get(self, workspace_id: WorkspaceId, app_id: AppId, tool: str) -> AttachedTool:
        with self._sessions() as session:
            return _record(session, _row(session, workspace_id, app_id, tool))

    def create(self, attached: AttachedTool, max_tools: int) -> None:
        mine = (
            AppToolAttachment.workspace_id == attached.workspace_id,
            AppToolAttachment.app_id == attached.app_id,
        )
        try:
            with self._sessions.begin() as session:
                _require_app(session, attached.workspace_id, attached.app_id, lock=True)
                names = set(session.scalars(select(AppToolAttachment.tool).where(*mine)))
                if attached.tool in names:
                    raise ToolAlreadyAttachedError
                if len(names) >= max_tools:
                    raise AppToolLimitError
                row = AppToolAttachment(
                    workspace_id=attached.workspace_id,
                    app_id=attached.app_id,
                    tool=attached.tool,
                    source=attached.source,
                    source_id=attached.source_id,
                    fingerprint=attached.fingerprint,
                    enabled=attached.enabled,
                    approver=attached.approver,
                )
                row.id = attached.id
                session.add(row)
                _write(session, row, attached)
        except IntegrityError as error:
            raise ToolAlreadyAttachedError from error

    def save(self, attached: AttachedTool) -> None:
        with self._sessions.begin() as session:
            row = _row(session, attached.workspace_id, attached.app_id, attached.tool, lock=True)
            _write(session, row, attached)

    def delete(self, workspace_id: WorkspaceId, app_id: AppId, tool: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(AppToolAttachment).where(
                    AppToolAttachment.workspace_id == workspace_id,
                    AppToolAttachment.app_id == app_id,
                    AppToolAttachment.tool == tool,
                )
            )

    def max_tool_calls(self, workspace_id: WorkspaceId, app_id: AppId) -> int | None:
        with self._sessions() as session:
            return session.scalar(select(App.max_tool_calls).where(App.workspace_id == workspace_id, App.id == app_id))

    def shows_activity(self, workspace_id: WorkspaceId, app_id: AppId) -> bool:
        statement = select(App.show_tool_activity).where(App.workspace_id == workspace_id, App.id == app_id)
        with self._sessions() as session:
            return bool(session.scalar(statement))

    def set_max_tool_calls(self, workspace_id: WorkspaceId, app_id: AppId, value: int | None) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(App).where(App.workspace_id == workspace_id, App.id == app_id).values(max_tool_calls=value)
            )


def detach_source(session: Session, workspace_id: WorkspaceId, source: ToolSource, source_id: object) -> None:
    """Remove the attachments of everything one deleted import, HTTP tool, MCP server, or app tool provided."""
    session.execute(
        delete(AppToolAttachment).where(
            AppToolAttachment.workspace_id == workspace_id,
            AppToolAttachment.source == source,
            AppToolAttachment.source_id == str(source_id),
        )
    )


def _require_app(session: Session, workspace_id: WorkspaceId, app_id: AppId, *, lock: bool = False) -> None:
    statement = select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)
    if session.scalar(statement.with_for_update() if lock else statement) is None:
        raise AppNotFoundError


def _row(
    session: Session, workspace_id: WorkspaceId, app_id: AppId, tool: str, *, lock: bool = False
) -> AppToolAttachment:
    statement = select(AppToolAttachment).where(
        AppToolAttachment.workspace_id == workspace_id,
        AppToolAttachment.app_id == app_id,
        AppToolAttachment.tool == tool,
    )
    row = session.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise ToolNotAttachedError
    return row


def _write(session: Session, row: AppToolAttachment, attached: AttachedTool) -> None:
    row.enabled = attached.enabled
    row.approver = attached.approver
    row.fingerprint = attached.fingerprint
    row.encrypted_settings = attached.encrypted_settings
    row.display_label = attached.display_label
    row.timeout_seconds = attached.timeout_seconds
    row.calls_per_minute = attached.calls_per_minute
    row.approval_timeout_seconds = attached.approval_timeout_seconds
    row.on_approval_timeout = attached.on_approval_timeout
    row.updated_at = utcnow()
    session.flush()
    session.execute(delete(AppToolRoleMode).where(AppToolRoleMode.attachment_id == row.id))
    session.add_all(
        AppToolRoleMode(
            workspace_id=row.workspace_id,
            attachment_id=row.id,
            role_id=role_id,
            mode=mode.mode,
            condition=_condition_json(mode.condition),
        )
        for role_id, mode in attached.modes.items()
    )
    session.flush()


def _record(session: Session, row: AppToolAttachment) -> AttachedTool:
    modes = session.scalars(select(AppToolRoleMode).where(AppToolRoleMode.attachment_id == row.id))
    return AttachedTool(
        id=AttachmentId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        app_id=AppId(row.app_id),
        tool=row.tool,
        source=row.source,
        source_id=row.source_id,
        fingerprint=row.fingerprint,
        modes={RoleId(m.role_id): RoleMode(m.mode, _condition(m.condition)) for m in modes},
        enabled=row.enabled,
        approver=row.approver,
        encrypted_settings=row.encrypted_settings,
        display_label=row.display_label,
        timeout_seconds=row.timeout_seconds,
        calls_per_minute=row.calls_per_minute,
        approval_timeout_seconds=row.approval_timeout_seconds,
        on_approval_timeout=row.on_approval_timeout,
    )


def _condition_json(condition: ApprovalCondition | None) -> dict[str, Any] | None:
    if condition is None:
        return None
    rules = [{"argument": r.argument, "operator": r.operator.value, "value": r.value} for r in condition.rules]
    return {"match": condition.match.value, "rules": rules}


def _condition(data: dict[str, Any] | None) -> ApprovalCondition | None:
    if data is None:
        return None
    rules = tuple(ApprovalRule(r["argument"], RuleOperator(r["operator"]), r.get("value")) for r in data["rules"])
    return ApprovalCondition(RuleMatch(data["match"]), rules)
