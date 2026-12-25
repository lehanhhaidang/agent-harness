"""Agents as workflow steps (spec P4-05, item 5).

An Agent node runs an ordinary chat run of the agent on the agent's hidden `workflow` channel, queued like a chat
message. The workflow waits meanwhile and goes on when that run ends. A node that defines its agent in place gets a
hidden agent of the workflow (`managed = "workflow_agent"`), whose prompt and tools follow the node's settings each
time it runs.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from domain.tools.policy import CallPolicy
from enums.chat import TERMINAL_STATUSES, MessageStatus
from enums.tool_policy import ToolApprover, ToolMode
from libs.caller import AppId, WorkspaceId
from services.apps.contracts import PromptStore
from services.chat.citations import without_citations
from services.chat.contracts import NestedRunStore, NewRun, Owner, RunId, RunPauses, RunQueue, RunStore, StopFlags
from services.tool_policy.contracts import AttachedTool, AttachmentId, ToolPolicyStore
from services.tools.contracts import ToolDefinition
from services.workflows.run_contracts import AgentState, DefinedAgent, NodeFailedError

MANAGED_WORKFLOW_AGENT = "workflow_agent"
MAX_TOOLS = 50
TITLE_LENGTH = 80
ENDED = TERMINAL_STATUSES


@dataclass(frozen=True, slots=True)
class AgentChannel:
    owner: Owner
    """The agent's hidden `workflow` deployment and its technical end user."""


class AgentStore(Protocol):
    def channel(self, workspace_id: WorkspaceId, app_id: UUID) -> AgentChannel:
        """Raises `NodeFailedError` (`agent_not_found`)."""
        ...

    def ensure_defined(
        self, workspace_id: WorkspaceId, workflow_id: UUID, node_key: str, model: tuple[str, str]
    ) -> AppId: ...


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
    stop_flags: StopFlags
    pauses: RunPauses | None = None
    """Needed only to stop a run that waits for a person."""

    def defined(self, workspace_id: WorkspaceId, agent: DefinedAgent) -> UUID:
        model = (str(agent.model.get("provider", "")), str(agent.model.get("model", "")))
        app_id = self.store.ensure_defined(workspace_id, agent.workflow_id, agent.node_key, model)
        history = self.prompts.history(workspace_id, app_id)
        if not history or history[0].content != agent.instructions:
            self.prompts.save_draft(workspace_id, app_id, agent.instructions)
            self.prompts.publish(workspace_id, app_id, agent.instructions, None)
        self._attach(workspace_id, app_id, agent.tools)
        return app_id

    def _attach(self, workspace_id: WorkspaceId, app_id: AppId, tools: Sequence[tuple[str, str]]) -> None:
        """Exactly the node's tools, each `allow` or `approval`."""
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
                policy=CallPolicy(ToolMode.APPROVAL if mode == "approval" else ToolMode.ALLOW),
                approver=ToolApprover.ADMIN,
            )
            if name in attached:
                self.attachments.save(fresh)
            else:
                self.attachments.create(fresh, MAX_TOOLS)

    def create(self, workspace_id: WorkspaceId, agent_id: UUID, message: str, run_id: UUID) -> UUID:
        if self.runs.load(RunId(run_id)) is not None:
            return run_id
        channel = self.store.channel(workspace_id, agent_id)
        conversation = self.nested.start_conversation(channel.owner, message[:TITLE_LENGTH] or None)
        return self.nested.create_run(
            channel.owner, conversation, NewRun(query=message, variables={}, id=RunId(run_id))
        )

    def launch(self, chat_run_id: UUID) -> None:
        self.queue.enqueue(RunId(chat_run_id))

    def stop(self, chat_run_id: UUID) -> None:
        run_id = RunId(chat_run_id)
        run = self.runs.load(run_id)
        if run is None or run.status in ENDED:
            return
        self.stop_flags.request_stop(run_id)
        if self.pauses is not None:
            self.pauses.cancel(run_id)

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
            answer=without_citations(run.answer, run.sources),
            sources=tuple(dict.fromkeys(s.document_name for s in run.sources if s.cited is not None)),
            input_tokens=run.usage.input_tokens,
            output_tokens=run.usage.output_tokens,
        )
