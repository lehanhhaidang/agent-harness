"""Agents as workflow steps: the hidden `workflow` channel of each agent, and the hidden agents nodes define
(spec P4-05, item 5)."""

import secrets
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, Deployment, EndUser, Workflow
from services.chat.contracts import Owner
from services.workflows.agents import MANAGED_WORKFLOW_AGENT, ROLE_NAME, AgentChannel
from services.workflows.run_contracts import NodeFailedError

TECHNICAL_SUBJECT = "workflow"
CHANNEL_NAME = "Workflows"
CODE_BYTES = 16


class SqlWorkflowAgentStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def channel(self, workspace_id: WorkspaceId, app_id: UUID, role_id: UUID) -> AgentChannel:
        """The agent's `workflow` channel and its technical end user, created on first use under a lock on the
        agent's row. The Setup Agent and other workflows' agents are not offered."""
        with self._sessions.begin() as session:
            app = session.scalar(
                select(App).where(App.workspace_id == workspace_id, App.id == app_id).with_for_update()
            )
            if app is None or app.managed not in {None, MANAGED_WORKFLOW_AGENT}:
                raise NodeFailedError("agent_not_found", "The chosen agent no longer exists.")
            role = session.scalar(select(AppRole).where(AppRole.app_id == app.id, AppRole.id == role_id))
            if role is None:
                raise NodeFailedError("role_not_found", "The chosen role no longer exists.")
            deployment_id, end_user_id = _channel(session, workspace_id, app.id)
            owner = Owner(workspace_id, AppId(app.id), DeploymentId(deployment_id), EndUserId(end_user_id))
            return AgentChannel(owner=owner, role=role.name)

    def ensure_defined(
        self, workspace_id: WorkspaceId, workflow_id: UUID, node_key: str, model: tuple[str, str]
    ) -> tuple[AppId, RoleId]:
        """The hidden agent of a node, with one role, created on first use and given `model`."""
        with self._sessions.begin() as session:
            workflow = session.scalar(
                select(Workflow)
                .where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
                .with_for_update()
            )
            if workflow is None:
                raise NodeFailedError("workflow_not_found", "The workflow no longer exists.")
            app = session.scalar(
                select(App).where(
                    App.workspace_id == workspace_id, App.workflow_id == workflow_id, App.workflow_node == node_key
                )
            )
            if app is None:
                app = App(
                    workspace_id=workspace_id,
                    name=f"Workflow {str(workflow_id)[:8]} {node_key}",
                    managed=MANAGED_WORKFLOW_AGENT,
                    workflow_id=workflow_id,
                    workflow_node=node_key,
                )
                session.add(app)
                session.flush()
            app.model_provider, app.model_name = model
            role_id = session.scalar(select(AppRole.id).where(AppRole.app_id == app.id, AppRole.name == ROLE_NAME))
            if role_id is None:
                role = AppRole(workspace_id=workspace_id, app_id=app.id, name=ROLE_NAME)
                session.add(role)
                session.flush()
                role_id = role.id
            return AppId(app.id), RoleId(role_id)


def _channel(session: Session, workspace_id: WorkspaceId, app_id: UUID) -> tuple[UUID, UUID]:
    deployment = session.scalar(
        select(Deployment).where(Deployment.app_id == app_id, Deployment.kind == DeploymentKind.WORKFLOW)
    )
    if deployment is None:
        deployment = Deployment(
            workspace_id=workspace_id,
            app_id=app_id,
            kind=DeploymentKind.WORKFLOW,
            name=CHANNEL_NAME,
            code=secrets.token_urlsafe(CODE_BYTES),
            history_enabled=False,
        )
        session.add(deployment)
        session.flush()
    end_user = session.scalar(
        select(EndUser.id).where(EndUser.deployment_id == deployment.id, EndUser.subject == TECHNICAL_SUBJECT)
    )
    if end_user is None:
        row = EndUser(
            workspace_id=workspace_id,
            app_id=app_id,
            deployment_id=deployment.id,
            subject=TECHNICAL_SUBJECT,
            is_anonymous=False,
            last_seen_at=utcnow(),
        )
        session.add(row)
        session.flush()
        end_user = row.id
    return deployment.id, end_user
