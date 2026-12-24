"""SQL implementation of `WorkflowListStore`. Every statement filters by `workspace_id`."""

from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import DeploymentId, WorkspaceId
from models import DeploymentWorkflow, WorkflowTool
from repositories.api_keys.api_key_repository import api_deployment
from repositories.tools.workflow_tool_repository import tool_records
from services.tools.workflow_tools import WorkflowToolId, WorkflowToolNotFoundError, WorkflowToolRecord


class SqlWorkflowListStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def listed(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> list[WorkflowToolRecord]:
        with self._sessions() as session:
            api_deployment(session, workspace_id, deployment_id)
            chosen = select(DeploymentWorkflow.workflow_tool_id).where(
                DeploymentWorkflow.workspace_id == workspace_id, DeploymentWorkflow.deployment_id == deployment_id
            )
            return tool_records(session, workspace_id, WorkflowTool.id.in_(chosen))

    def replace(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, tool_ids: Sequence[WorkflowToolId]
    ) -> None:
        wanted = set(tool_ids)
        with self._sessions.begin() as session:
            api_deployment(session, workspace_id, deployment_id, for_update=True)
            mine = select(WorkflowTool.id).where(WorkflowTool.workspace_id == workspace_id, WorkflowTool.id.in_(wanted))
            if set(session.scalars(mine)) != wanted:
                raise WorkflowToolNotFoundError
            session.execute(
                delete(DeploymentWorkflow).where(
                    DeploymentWorkflow.workspace_id == workspace_id, DeploymentWorkflow.deployment_id == deployment_id
                )
            )
            session.add_all(
                DeploymentWorkflow(workspace_id=workspace_id, deployment_id=deployment_id, workflow_tool_id=tool_id)
                for tool_id in wanted
            )
