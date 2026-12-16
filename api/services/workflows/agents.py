"""Agents as workflow steps (spec P4-05, item 5).

An Agent node runs an ordinary chat run of the agent on the agent's hidden `workflow` channel, as the chosen role,
queued like a chat message. The workflow waits meanwhile and goes on when that run ends. A node that defines its
agent in place gets a hidden agent of the workflow (`managed = "workflow_agent"`) with one role, whose prompt and
tools follow the node's settings each time it runs.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from domain.tools.policy import RoleMode
from enums.chat import MessageStatus
from enums.tool_policy import ToolApprover, ToolMode
from libs.caller import AppId, RoleId, WorkspaceId
from services.apps.contracts import PromptStore
from services.chat.contracts import NestedRunStore, NewRun, Owner, RunId, RunQueue, RunStore
from services.tool_policy.contracts import AttachedTool, AttachmentId, ToolPolicyStore
from services.tools.contracts import ToolDefinition
from services.workflows.run_contracts import AgentState, DefinedAgent, NodeFailedError

MANAGED_WORKFLOW_AGENT = "workflow_agent"
ROLE_NAME = "agent"
MAX_TOOLS = 50
TITLE_LENGTH = 80
ENDED = {MessageStatus.SUCCEEDED, MessageStatus.FAILED, MessageStatus.STOPPED}


@dataclass(frozen=True, slots=True)
class AgentChannel:
    owner: Owner
    """The agent's hidden `workflow` deployment and its technical end user."""
    role: str


class AgentStore(Protocol):
    def channel(self, workspace_id: WorkspaceId, app_id: UUID, role_id: UUID) -> AgentChannel:
        """Raises `NodeFailedError` (`agent_not_found`, `role_not_found`)."""
        ...

    def ensure_defined(
        self, workspace_id: WorkspaceId, workflow_id: UUID, node_key: str, model: tuple[str, str]
    ) -> tuple[AppId, RoleId]: ...


class ToolDefinitions(Protocol):
    def definitions(self, workspace_id: WorkspaceId | None = None) -> list[ToolDefinition]: ...


@dataclass(frozen=True, slots=True)
class WorkflowAgentService:
    """Implements `WorkflowAgents`."""

    store: AgentStore
    nested: NestedRunStore
    runs: RunStore
    queue: RunQueue
    prompts: PromptStore
    attachments: ToolPolicyStore
    tools: ToolDefinitions
    new_id: Callable[[], UUID]

    def defined(self, workspace_id: WorkspaceId, agent: DefinedAgent) -> tuple[UUID, UUID]:
        model = (str(agent.model.get("provider", "")), str(agent.model.get("model", "")))
        app_id, role_id = self.store.ensure_defined(workspace_id, agent.workflow_id, agent.node_key, model)
        history = self.prompts.history(workspace_id, role_id)
        if not history or history[0].content != agent.instructions:
            self.prompts.save_draft(workspace_id, role_id, agent.instructions)
            self.prompts.publish(workspace_id, role_id, agent.instructions, None)
        self._attach(workspace_id, app_id, role_id, agent.tools)
        return app_id, role_id

    def _attach(
        self, workspace_id: WorkspaceId, app_id: AppId, role_id: RoleId, tools: Sequence[tuple[str, str]]
    ) -> None:
        """Exactly the node's tools, each `allow` or `approval` for the agent's one role."""
        wanted = dict(tools)
        definitions = {d.name: d for d in self.tools.definitions(workspace_id)}
        attached = {a.tool: a for a in self.attachments.list(workspace_id, app_id)}
        for name in attached.keys() - wanted.keys():
            self.attachments.delete(workspace_id, app_id, name)
        for name, mode in wanted.items():
            definition = definitions.get(name)
            if definition is None:
                raise NodeFailedError("tool_not_found", f"The tool {name} no longer exists in the workspace.")
            fresh = AttachedTool(
                id=attached[name].id if name in attached else AttachmentId(self.new_id()),
                workspace_id=workspace_id,
                app_id=app_id,
                tool=name,
                source=definition.source,
                source_id=definition.plugin,
                fingerprint=definition.fingerprint,
                modes={role_id: RoleMode(ToolMode.APPROVAL if mode == "approval" else ToolMode.ALLOW)},
                approver=ToolApprover.ADMIN,
            )
            if name in attached:
                self.attachments.save(fresh)
            else:
                self.attachments.create(fresh, MAX_TOOLS)

    def create(self, workspace_id: WorkspaceId, agent_id: UUID, role_id: UUID, message: str) -> UUID:
        channel = self.store.channel(workspace_id, agent_id, role_id)
        conversation = self.nested.start_conversation(channel.owner, channel.role, message[:TITLE_LENGTH] or None)
        run_id = self.nested.create_run(
            channel.owner,
            conversation,
            NewRun(
                role=channel.role,
                role_ids=(RoleId(role_id),),
                query=message,
                variables={"user.role": channel.role},
            ),
        )
        return run_id

    def launch(self, chat_run_id: UUID) -> None:
        self.queue.enqueue(RunId(chat_run_id))

    def state(self, chat_run_id: UUID) -> AgentState:
        run = self.runs.load(RunId(chat_run_id))
        if run is None:
            return AgentState(finished=True, error_code="agent_run_missing")
        if run.status not in ENDED:
            return AgentState(finished=False)
        if run.status is not MessageStatus.SUCCEEDED:
            return AgentState(finished=True, error_code=run.error_code or f"agent_{run.status.value}")
        return AgentState(
            finished=True,
            answer=run.answer,
            sources=tuple(dict.fromkeys(source.document_name for source in run.sources)),
            input_tokens=run.usage.input_tokens,
            output_tokens=run.usage.output_tokens,
        )
