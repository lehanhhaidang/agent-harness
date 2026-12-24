"""SQL implementation of `WorkflowToolStore`. Every statement but `calling_chat`'s filters by `workspace_id`."""

from itertools import starmap
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import HIDDEN_DEPLOYMENT_KINDS
from enums.tools import ToolSource
from enums.workflows import NodeType
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import App, Deployment, Message, Workflow, WorkflowNodeRun, WorkflowRun, WorkflowTool, WorkflowVersion
from repositories.tool_policy.attachment_repository import detach_source
from services.chat.contracts import RunId
from services.tools.custom_contracts import ToolNameTakenError
from services.tools.workflow_tools import (
    CallingChat,
    WorkflowAlreadyToolError,
    WorkflowToolId,
    WorkflowToolInput,
    WorkflowToolInvalidError,
    WorkflowToolNotFoundError,
    WorkflowToolRecord,
)
from services.workflows.contracts import WorkflowId

MAX_CHAIN = 20
"""Nested chat runs walked at most; no allowed depth reaches it."""


class SqlWorkflowToolStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[WorkflowToolRecord]:
        with self._sessions() as session:
            return tool_records(session, workspace_id)

    def create(self, workspace_id: WorkspaceId, name: str, data: WorkflowToolInput) -> WorkflowToolRecord:
        try:
            with self._sessions.begin() as session:
                mine = select(Workflow.id).where(Workflow.workspace_id == workspace_id, Workflow.id == data.workflow_id)
                if session.scalar(mine) is None:
                    raise WorkflowToolInvalidError
                taken = select(WorkflowTool.id).where(WorkflowTool.workflow_id == data.workflow_id)
                if session.scalar(taken) is not None:
                    raise WorkflowAlreadyToolError
                row = WorkflowTool(
                    workspace_id=workspace_id,
                    workflow_id=data.workflow_id,
                    name=name,
                    label=data.label,
                    description=data.description,
                )
                session.add(row)
                session.flush()
                return _get(session, workspace_id, WorkflowToolId(row.id))
        except IntegrityError as error:
            raise ToolNameTakenError from error

    def update(
        self, workspace_id: WorkspaceId, tool_id: WorkflowToolId, label: str, description: str
    ) -> WorkflowToolRecord:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(WorkflowTool)
                .where(WorkflowTool.workspace_id == workspace_id, WorkflowTool.id == tool_id)
                .with_for_update()
            )
            if row is None:
                raise WorkflowToolNotFoundError
            row.label, row.description, row.updated_at = label, description, utcnow()
            session.flush()
            return _get(session, workspace_id, tool_id)

    def delete(self, workspace_id: WorkspaceId, tool_id: WorkflowToolId) -> None:
        with self._sessions.begin() as session:
            detach_source(session, workspace_id, ToolSource.WORKFLOW, tool_id)
            session.execute(
                delete(WorkflowTool).where(WorkflowTool.workspace_id == workspace_id, WorkflowTool.id == tool_id)
            )

    def calling_chat(self, run_id: RunId) -> CallingChat | None:
        with self._sessions() as session:
            runs = _nested_runs(session, run_id)
            if not runs:
                return None
            root = runs[-1]
            agents = [str(run.app_id) for run in reversed(runs)]
            return CallingChat(
                agent_name=session.scalar(select(App.name).where(App.id == runs[0].app_id)) or "",
                conversation=_visible_conversation(session, root),
                chain=(*_workflows_above(session, root.id), *agents),
            )


def tool_records(session: Session, workspace_id: WorkspaceId, *only: ColumnElement[bool]) -> list[WorkflowToolRecord]:
    """Workflow tools by name, those that match `only`."""
    rows = session.execute(_joined(workspace_id).where(*only).order_by(WorkflowTool.name)).all()
    return list(starmap(_record, rows))


def _nested_runs(session: Session, run_id: RunId) -> list[Message]:
    """The chat run, then the one that called its agent as a tool, and so on up."""
    runs: list[Message] = []
    current: UUID | None = run_id
    while current is not None and len(runs) < MAX_CHAIN:
        run = session.get(Message, current)
        if run is None:
            break
        runs.append(run)
        current = run.parent_run_id
    return runs


def _workflows_above(session: Session, chat_run_id: UUID) -> tuple[str, ...]:
    """When an Agent step of a workflow started the chat run: that workflow and everything that led to its run."""
    found = session.execute(
        select(WorkflowRun.workflow_id, WorkflowRun.execution)
        .join(WorkflowNodeRun, WorkflowNodeRun.run_id == WorkflowRun.id)
        .where(WorkflowNodeRun.waiting_on == chat_run_id)
    ).first()
    if found is None:
        return ()
    workflow_id, execution = found
    return (*(execution or {}).get("ancestors", []), str(workflow_id))


def _visible_conversation(session: Session, run: Message) -> tuple[UUID, UUID] | None:
    shown = session.scalar(
        select(App.id)
        .join(Deployment, Deployment.app_id == App.id)
        .where(
            App.id == run.app_id,
            App.managed.is_(None),
            Deployment.id == run.deployment_id,
            Deployment.kind.not_in(HIDDEN_DEPLOYMENT_KINDS),
        )
    )
    return None if shown is None else (run.app_id, run.conversation_id)


def _joined(workspace_id: WorkspaceId) -> Select[WorkflowTool, Workflow, dict[str, Any]]:
    return (
        select(WorkflowTool, Workflow, WorkflowVersion.graph)
        .join(Workflow, Workflow.id == WorkflowTool.workflow_id)
        .outerjoin(
            WorkflowVersion,
            and_(WorkflowVersion.workflow_id == Workflow.id, WorkflowVersion.version == Workflow.published_version),
        )
        .where(WorkflowTool.workspace_id == workspace_id)
    )


def _get(session: Session, workspace_id: WorkspaceId, tool_id: WorkflowToolId) -> WorkflowToolRecord:
    row, workflow, graph = session.execute(_joined(workspace_id).where(WorkflowTool.id == tool_id)).one()
    return _record(row, workflow, graph)


def _record(row: WorkflowTool, workflow: Workflow, graph: dict[str, Any] | None) -> WorkflowToolRecord:
    start = next((n for n in (graph or {}).get("nodes", []) if n.get("type") == NodeType.START), {})
    return WorkflowToolRecord(
        id=WorkflowToolId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        workflow_id=WorkflowId(row.workflow_id),
        workflow_name=workflow.name,
        name=row.name,
        label=row.label,
        description=row.description,
        inputs=(start.get("settings") or {}).get("inputs"),
        ready=workflow.enabled and graph is not None,
    )
