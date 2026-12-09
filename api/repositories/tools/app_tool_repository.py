"""SQL implementation of `AppToolStore`. Every statement filters by `workspace_id`.

Creating an app tool also creates its hidden `app_tool` deployment on the called app and one technical
end user there, in the same transaction, so nested runs keep the usual owner chain.
"""

from itertools import starmap
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from enums.tools import ToolSource
from libs.caller import AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, AppTool, Deployment, EndUser
from repositories.tool_policy.attachment_repository import detach_source
from services.tools.app_tools import (
    AppToolId,
    AppToolInput,
    AppToolInvalidError,
    AppToolNotFoundError,
    AppToolRecord,
)
from services.tools.custom_contracts import ToolNameTakenError

TECHNICAL_SUBJECT = "app-tool"
DEPLOYMENT_NAME_PREFIX = "Tool: "
DEPLOYMENT_NAME_LENGTH = 255


class SqlAppToolStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[AppToolRecord]:
        with self._sessions() as session:
            rows = session.execute(_joined().where(AppTool.workspace_id == workspace_id).order_by(AppTool.name)).all()
            return list(starmap(_record, rows))

    def get(self, workspace_id: WorkspaceId, tool_id: AppToolId) -> AppToolRecord:
        with self._sessions() as session:
            return self._get(session, workspace_id, tool_id)

    def create(self, workspace_id: WorkspaceId, name: str, data: AppToolInput, code: str) -> AppToolRecord:
        try:
            with self._sessions.begin() as session:
                _check_target(session, workspace_id, data)
                deployment = Deployment(
                    workspace_id=workspace_id,
                    app_id=data.app_id,
                    kind=DeploymentKind.APP_TOOL,
                    name=_deployment_name(data.label),
                    code=code,
                    history_enabled=False,
                )
                session.add(deployment)
                session.flush()
                end_user = EndUser(
                    workspace_id=workspace_id,
                    app_id=data.app_id,
                    deployment_id=deployment.id,
                    subject=TECHNICAL_SUBJECT,
                    is_anonymous=False,
                    last_seen_at=utcnow(),
                )
                session.add(end_user)
                session.flush()
                row = AppTool(
                    workspace_id=workspace_id,
                    app_id=data.app_id,
                    run_as_role_id=data.run_as_role_id,
                    deployment_id=deployment.id,
                    end_user_id=end_user.id,
                    name=name,
                    label=data.label.strip(),
                    description=data.description.strip(),
                )
                session.add(row)
                session.flush()
                return self._get(session, workspace_id, AppToolId(row.id))
        except IntegrityError as error:
            raise ToolNameTakenError from error

    def update(self, workspace_id: WorkspaceId, tool_id: AppToolId, name: str, data: AppToolInput) -> AppToolRecord:
        try:
            with self._sessions.begin() as session:
                row = self._row(session, workspace_id, tool_id)
                _check_target(session, workspace_id, data)
                if UUID(str(row.app_id)) != UUID(str(data.app_id)):
                    raise AppToolInvalidError("The app of an app tool cannot change; create a new tool instead.")
                row.run_as_role_id = data.run_as_role_id
                row.name = name
                row.label = data.label.strip()
                row.description = data.description.strip()
                row.updated_at = utcnow()
                session.flush()
                return self._get(session, workspace_id, tool_id)
        except IntegrityError as error:
            raise ToolNameTakenError from error

    def delete(self, workspace_id: WorkspaceId, tool_id: AppToolId) -> None:
        with self._sessions.begin() as session:
            row = session.scalar(select(AppTool).where(AppTool.workspace_id == workspace_id, AppTool.id == tool_id))
            if row is None:
                return
            detach_source(session, workspace_id, ToolSource.APP, tool_id)
            session.execute(
                delete(Deployment).where(Deployment.workspace_id == workspace_id, Deployment.id == row.deployment_id)
            )

    @staticmethod
    def _row(session: Session, workspace_id: WorkspaceId, tool_id: AppToolId) -> AppTool:
        row = session.scalar(
            select(AppTool).where(AppTool.workspace_id == workspace_id, AppTool.id == tool_id).with_for_update()
        )
        if row is None:
            raise AppToolNotFoundError
        return row

    @staticmethod
    def _get(session: Session, workspace_id: WorkspaceId, tool_id: AppToolId) -> AppToolRecord:
        found = session.execute(_joined().where(AppTool.workspace_id == workspace_id, AppTool.id == tool_id)).first()
        if found is None:
            raise AppToolNotFoundError
        return _record(*found)


def _joined():
    return (
        select(AppTool, App.name, AppRole.name)
        .join(App, App.id == AppTool.app_id)
        .join(AppRole, AppRole.id == AppTool.run_as_role_id)
    )


def _record(row: AppTool, app_name: str, role_name: str) -> AppToolRecord:
    return AppToolRecord(
        id=AppToolId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        app_id=AppId(row.app_id),
        app_name=app_name,
        run_as_role_id=RoleId(row.run_as_role_id),
        role_name=role_name,
        deployment_id=DeploymentId(row.deployment_id),
        end_user_id=EndUserId(row.end_user_id),
        name=row.name,
        label=row.label,
        description=row.description,
    )


def _check_target(session: Session, workspace_id: WorkspaceId, data: AppToolInput) -> None:
    """The app is in the workspace and the role is one of its roles."""
    role_app = session.scalar(
        select(AppRole.app_id)
        .join(App, App.id == AppRole.app_id)
        .where(App.workspace_id == workspace_id, AppRole.id == data.run_as_role_id)
    )
    if role_app is None or UUID(str(role_app)) != UUID(str(data.app_id)):
        raise AppToolInvalidError


def _deployment_name(label: str) -> str:
    return f"{DEPLOYMENT_NAME_PREFIX}{label.strip()}"[:DEPLOYMENT_NAME_LENGTH]
