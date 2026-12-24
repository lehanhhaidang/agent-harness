"""Workflows as tools (spec W10-02): an agent starts a published workflow and goes on without its result.

Invariants:
- Only a published workflow that is on is offered or started; its Start fields are the tool's arguments.
- One call starts at most one run: the run's id derives from the call's idempotency key.
- A call never reaches a workflow already in the chain of agents and workflows that led to it
  (`workflow_tool_loop`), nor a chain longer than the limit (`workflow_tool_depth_exceeded`). The chain is read back
  from stored runs, not carried in memory.
- Who chats comes from the run (`ToolContext`), never from the model's arguments.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NewType, Protocol
from uuid import UUID, uuid5

from domain.tools.naming import SEPARATOR, identifier_from, model_safe_name
from enums.tools import ToolErrorCode, ToolSource
from libs.caller import AdminCaller, WorkspaceId
from services.chat.contracts import RunId, RunTool, ToolCall, ToolOutcome
from services.tools.contracts import ToolContext, ToolDefinition, ToolHints, ToolsError
from services.workflows.contracts import WorkflowId, WorkflowsError
from services.workflows.run_contracts import AgentStart, InvalidInputsError, TooManyRunsError, WorkflowRunId

WorkflowToolId = NewType("WorkflowToolId", UUID)
WORKFLOW_PREFIX = "workflow"
STARTED_GUIDANCE = (
    "This starts a background job and returns at once, without its result. Tell the user that it has started, never "
    "that it is done."
)
NO_ARGUMENTS: Mapping[str, Any] = {"type": "object", "properties": {}}


@dataclass(frozen=True, slots=True)
class WorkflowToolRecord:
    id: WorkflowToolId
    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    workflow_name: str
    name: str
    """The tool name, `workflow__<identifier>`. It never changes: agents hold the tool by it."""
    label: str
    description: str
    inputs: Mapping[str, Any] | None
    """The published Start step's form schema; None without fields."""
    ready: bool
    """Published and on."""


@dataclass(frozen=True, slots=True)
class WorkflowToolInput:
    workflow_id: WorkflowId
    label: str
    description: str


@dataclass(frozen=True, slots=True)
class CallingChat:
    """Where a chat run stands: its agent, the conversation a person sees, and what led to it."""

    agent_name: str
    conversation: tuple[UUID, UUID] | None
    """Agent id and conversation id; None when admins cannot open the chat (a hidden one)."""
    chain: tuple[str, ...]
    """Ids of the agents and workflows that led here, first to last, ending with the calling agent."""


class WorkflowToolNotFoundError(ToolsError):
    message = "This workflow tool does not exist."


class WorkflowToolInvalidError(ToolsError):
    message = "The workflow does not exist in this workspace."


class WorkflowAlreadyToolError(ToolsError):
    message = "This workflow is already offered as a tool."


class WorkflowToolStore(Protocol):
    """Every method but `calling_chat` is scoped to one workspace."""

    def list(self, workspace_id: WorkspaceId) -> list[WorkflowToolRecord]: ...

    def create(self, workspace_id: WorkspaceId, name: str, data: WorkflowToolInput) -> WorkflowToolRecord:
        """Raises `WorkflowToolInvalidError`, `WorkflowAlreadyToolError`, or `ToolNameTakenError`."""
        ...

    def update(
        self, workspace_id: WorkspaceId, tool_id: WorkflowToolId, label: str, description: str
    ) -> WorkflowToolRecord:
        """Raises `WorkflowToolNotFoundError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, tool_id: WorkflowToolId) -> None:
        """Also detaches it from every agent."""
        ...

    def calling_chat(self, run_id: RunId) -> CallingChat | None:
        """None when the run is gone."""
        ...


class WorkflowStarter(Protocol):
    def start_for_agent(self, start: AgentStart) -> WorkflowRunId: ...


class LateWorkflowStarter:
    """A `WorkflowStarter` given its target once, at startup: workflows run tools, and this tool runs workflows."""

    def __init__(self) -> None:
        self._target: WorkflowStarter | None = None

    def use(self, target: WorkflowStarter) -> None:
        self._target = target

    def start_for_agent(self, start: AgentStart) -> WorkflowRunId:
        if self._target is None:
            raise RuntimeError("workflows were used before startup finished")
        return self._target.start_for_agent(start)


@dataclass(frozen=True, slots=True)
class WorkflowToolService:
    """Every admin (owner or admin) may offer workflows as tools."""

    store: WorkflowToolStore
    workflows: WorkflowStarter
    max_depth: int = 3
    """Agents and workflows a chain may hold before the workflow being called."""

    def list_tools(self, caller: AdminCaller) -> list[WorkflowToolRecord]:
        return self.store.list(caller.workspace_id)

    def create(self, caller: AdminCaller, data: WorkflowToolInput) -> WorkflowToolRecord:
        """Raises `WorkflowToolInvalidError`, `WorkflowAlreadyToolError`, or `ToolNameTakenError`."""
        label, description = _checked(data.label, data.description)
        return self.store.create(
            caller.workspace_id, tool_name(label), WorkflowToolInput(data.workflow_id, label, description)
        )

    def update(self, caller: AdminCaller, tool_id: WorkflowToolId, label: str, description: str) -> WorkflowToolRecord:
        """The workflow and the tool name stay. Raises `WorkflowToolNotFoundError` or `WorkflowToolInvalidError`."""
        return self.store.update(caller.workspace_id, tool_id, *_checked(label, description))

    def delete(self, caller: AdminCaller, tool_id: WorkflowToolId) -> None:
        self.store.delete(caller.workspace_id, tool_id)

    def definitions(self, workspace_id: WorkspaceId) -> Sequence[ToolDefinition]:
        return [
            ToolDefinition(
                name=r.name,
                description=_description(r),
                parameters=_parameters(r),
                source=ToolSource.WORKFLOW,
                plugin=str(r.id),
                hints=ToolHints(),
            )
            for r in self.store.list(workspace_id)
            if r.ready
        ]

    def run_tool(self, tool: str, context: ToolContext) -> RunTool | None:
        """The workflow tool named `tool` for one run, or None when none by that name can run."""
        record = next((r for r in self.store.list(context.workspace_id) if r.name == tool and r.ready), None)
        if record is None:
            return None

        def invoke(call: ToolCall) -> ToolOutcome:
            return self._call(record, context, call)

        return RunTool(
            name=record.name,
            description=_description(record),
            parameters=_parameters(record),
            invoke=invoke,
            label=record.label,
            repeatable=True,
        )

    def _call(self, record: WorkflowToolRecord, context: ToolContext, call: ToolCall) -> ToolOutcome:
        chat = self.store.calling_chat(RunId(context.run_id))
        if chat is None or call.idempotency_key is None:
            return ToolOutcome.error(ToolErrorCode.WORKFLOW_UNAVAILABLE, "This tool only works in a chat.")
        return self._refusal(record, chat.chain) or self._start(record, context, chat, call)

    def _refusal(self, record: WorkflowToolRecord, chain: tuple[str, ...]) -> ToolOutcome | None:
        if str(record.workflow_id) in chain:
            return ToolOutcome.error(
                ToolErrorCode.WORKFLOW_TOOL_LOOP, f"{record.label} is already running in this chain of calls."
            )
        if len(chain) > self.max_depth:
            return ToolOutcome.error(
                ToolErrorCode.WORKFLOW_TOOL_DEPTH_EXCEEDED,
                "Agents and workflows are already nested as deep as this workspace allows.",
            )
        return None

    def _start(
        self, record: WorkflowToolRecord, context: ToolContext, chat: CallingChat, call: ToolCall
    ) -> ToolOutcome:
        requester = context.requester
        origin: dict[str, Any] = {"agent_id": str(context.app_id), "agent_name": chat.agent_name}
        if chat.conversation is not None:
            chat_agent, conversation = chat.conversation
            origin |= {"chat_agent_id": str(chat_agent), "conversation_id": str(conversation)}
        try:
            run_id = self.workflows.start_for_agent(
                AgentStart(
                    workspace_id=context.workspace_id,
                    workflow_id=record.workflow_id,
                    reserved_id=WorkflowRunId(uuid5(record.workflow_id, call.idempotency_key or call.call_id)),
                    inputs=call.arguments,
                    caller={
                        "agent_id": str(context.app_id),
                        "user_id": requester.subject,
                        "attributes": dict(requester.attributes),
                    },
                    chain=chat.chain,
                    origin=origin,
                )
            )
        except InvalidInputsError as error:
            return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, str(error))
        except TooManyRunsError:
            return ToolOutcome.error(
                ToolErrorCode.WORKFLOW_BUSY, "Too many of these jobs are waiting. Nothing was started; try again later."
            )
        except WorkflowsError:
            return ToolOutcome.error(
                ToolErrorCode.WORKFLOW_UNAVAILABLE, "This job is turned off, so nothing was started. Tell the user."
            )
        return ToolOutcome.ok(json.dumps({"status": "started", "run_id": str(run_id), "note": STARTED_GUIDANCE}))


def tool_name(label: str) -> str:
    return model_safe_name(f"{WORKFLOW_PREFIX}{SEPARATOR}{identifier_from(label)}")


def _checked(label: str, description: str) -> tuple[str, str]:
    label, description = label.strip(), description.strip()
    if not label or not description:
        raise WorkflowToolInvalidError("The name and the description are required.")
    return label, description


def _description(record: WorkflowToolRecord) -> str:
    return f"{record.description}\n\n{STARTED_GUIDANCE}"


def _parameters(record: WorkflowToolRecord) -> dict[str, Any]:
    return {**(record.inputs or NO_ARGUMENTS), "additionalProperties": False}
