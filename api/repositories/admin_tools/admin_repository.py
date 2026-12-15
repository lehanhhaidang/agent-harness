"""SQL implementation of `AdminCallers` and `AdminToolUse`, and the deployment checks of admin tools (spec P4-02)."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, sessionmaker

from enums.accounts import AccountStatus, WorkspaceRole
from enums.deployments import DeploymentKind
from libs.caller import AccountId, AdminCaller, AppId, DeploymentId, WorkspaceId
from models import Account, AppToolAttachment, Deployment, EndUser, Message, WorkspaceMember
from services.admin_tools.contracts import ADMIN_DEPLOYMENTS

ADMINISTERING = (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


class SqlAdminTools:
    """`tool_names` are the admin tools' names, from the admin plugin's manifest."""

    def __init__(self, session_factory: sessionmaker[Session], tool_names: Collection[str]) -> None:
        self._sessions = session_factory
        self._names = tuple(tool_names)

    def admin_of(self, workspace_id: WorkspaceId, run_id: UUID) -> AdminCaller | None:
        """Read in one query, now: a role changed or an account disabled since the chat began counts at once."""
        statement = (
            select(Account.id, WorkspaceMember.role)
            .select_from(Message)
            .join(EndUser, EndUser.id == Message.end_user_id)
            .join(Deployment, Deployment.id == Message.deployment_id)
            .join(Account, Account.id == EndUser.account_id)
            .join(
                WorkspaceMember,
                (WorkspaceMember.account_id == Account.id) & (WorkspaceMember.workspace_id == workspace_id),
            )
            .where(
                Message.id == run_id,
                Message.workspace_id == workspace_id,
                Deployment.workspace_id == workspace_id,
                Deployment.kind.in_(ADMIN_DEPLOYMENTS),
                Account.status == AccountStatus.ACTIVE,
                WorkspaceMember.role.in_(ADMINISTERING),
            )
        )
        with self._sessions() as session:
            row = session.execute(statement).first()
        if row is None:
            return None
        account_id, role = row
        return AdminCaller(account_id=AccountId(account_id), workspace_id=workspace_id, role=role)

    def has_admin_tools(self, workspace_id: WorkspaceId, app_id: AppId) -> bool:
        if not self._names:
            return False
        statement = select(
            exists().where(
                AppToolAttachment.workspace_id == workspace_id,
                AppToolAttachment.app_id == app_id,
                AppToolAttachment.tool.in_(self._names),
            )
        )
        with self._sessions() as session:
            return bool(session.scalar(statement))

    def open_channels(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[DeploymentKind, ...]:
        """Enabled deployments of the app other than the admin ones, including its hidden `app_tool` channel."""
        statement = (
            select(Deployment.kind)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.app_id == app_id,
                Deployment.enabled.is_(True),
                Deployment.kind.not_in(ADMIN_DEPLOYMENTS),
            )
            .distinct()
        )
        with self._sessions() as session:
            return tuple(sorted(session.scalars(statement), key=lambda kind: kind.value))

    def deployment_kind(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentKind | None:
        statement = select(Deployment.kind).where(
            Deployment.id == deployment_id, Deployment.workspace_id == workspace_id
        )
        with self._sessions() as session:
            return session.scalar(statement)
