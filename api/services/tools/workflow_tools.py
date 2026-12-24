"""Workflows as tools (specs W10-02 and W10-03): an agent starts a published workflow, and goes on without its result
or waits for it, as the admin set for that agent.

Invariants:
- Only a published workflow that is on is offered or started; its Start fields are the tool's arguments.
- One call starts at most one run: the run's id derives from the call's idempotency key.
- A call never reaches a workflow already in the chain of agents and workflows that led to it
  (`workflow_tool_loop`), nor a chain longer than the limit (`workflow_tool_depth_exceeded`). The chain is read back
  from stored runs, not carried in memory.
- A call that waits holds no worker: the chat run pauses, and the same call, made again, finds its run and reads the
  result. Why a step failed stays with admins, except the message of a Stop and Error step, which they wrote.
- Who chats comes from the run (`ToolContext`), never from the model's arguments.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NewType, Protocol
from uuid import UUID, uuid5

from domain.tools.naming import SEPARATOR, identifier_from, model_safe_name
from enums.providers import FieldType
from enums.tools import ToolErrorCode, ToolSource
from enums.workflows import WorkflowRunStatus
from libs.caller import AdminCaller, WorkspaceId
from services.chat.contracts import RunId, RunTool, ToolCall, ToolOutcome, WorkflowWait
from services.providers.contracts import FormField
from services.tools.contracts import ToolContext, ToolDefinition, ToolHints, ToolsError
from services.workflows.contracts import WorkflowId, WorkflowsError
from services.workflows.reports import DEFAULT_FAILED_TEXT, Report
from services.workflows.run_contracts import (
    TERMINAL,
    AgentResult,
    AgentStart,
    InvalidInputsError,
    TooManyRunsError,
    WorkflowRunId,
)

WorkflowToolId = NewType("WorkflowToolId", UUID)
WORKFLOW_PREFIX = "workflow"
TOOL_NAME_START = f"{WORKFLOW_PREFIX}{SEPARATOR}"
NOTIFY, NOTIFY_TEXT, NOTIFY_FAILED_TEXT = "notify", "notify_text", "notify_failed_text"
WILL_REPORT = "Its result will be posted here when it ends, so the user needs to do nothing."
STARTED_GUIDANCE = (
    "This starts a background job and returns at once, without its result. Tell the user that it has started, never "
    "that it is done."
)
RESULT_GUIDANCE = "This runs a job and answers with its result, which may take a while."
STILL_RUNNING = "The job is not finished yet and goes on by itself. Tell the user so, never that it is done."
REPLY, WAIT_SECONDS, ON_STOP = "reply", "wait_seconds", "on_stop"
STARTED, RESULT = "started", "result"
SUGGESTED_WAIT_SECONDS = 300
MIN_WAIT_SECONDS = 5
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

    def result_for_agent(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> AgentResult | None:
        """How the run stands; None when it is gone."""
        ...

    def report_for_agent(self, workspace_id: WorkspaceId, run_id: WorkflowRunId, report: Report) -> bool:
        """Have the run report to the conversation when it ends. False when it already ended."""
        ...

    def stop_for_agent(self, workspace_id: WorkspaceId, run_id: UUID) -> None: ...


class LateWorkflowStarter:
    """A `WorkflowStarter` given its target once, at startup: workflows run tools, and this tool runs workflows."""

    def __init__(self) -> None:
        self._target: WorkflowStarter | None = None

    def use(self, target: WorkflowStarter) -> None:
        self._target = target

    @property
    def target(self) -> WorkflowStarter:
        if self._target is None:
            raise RuntimeError("workflows were used before startup finished")
        return self._target

    def start_for_agent(self, start: AgentStart) -> WorkflowRunId:
        return self.target.start_for_agent(start)

    def result_for_agent(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> AgentResult | None:
        return self.target.result_for_agent(workspace_id, run_id)

    def report_for_agent(self, workspace_id: WorkspaceId, run_id: WorkflowRunId, report: Report) -> bool:
        return self.target.report_for_agent(workspace_id, run_id, report)

    def stop_for_agent(self, workspace_id: WorkspaceId, run_id: UUID) -> None:
        self.target.stop_for_agent(workspace_id, run_id)


def workflow_tool_settings(max_wait_seconds: int) -> tuple[FormField, ...]:
    """What an admin sets for a workflow tool on one agent. The defaults only start the workflow."""
    return (
        FormField(
            REPLY,
            "Answer with",
            FieldType.SELECT,
            default=STARTED,
            options=(STARTED, RESULT),
            help="started: the agent only says that the job began. result: it waits and answers with the outputs of "
            "the End step, which anyone who chats with this agent can then read.",
        ),
        FormField(
            WAIT_SECONDS,
            "Longest wait in seconds",
            FieldType.NUMBER,
            default=str(min(SUGGESTED_WAIT_SECONDS, max_wait_seconds)),
            minimum=MIN_WAIT_SECONDS,
            maximum=max_wait_seconds,
            help="Only with result. After this the agent says the job is not finished; the workflow goes on.",
        ),
        FormField(
            ON_STOP,
            "When the chat is stopped",
            FieldType.SELECT,
            default="stop",
            options=("stop", "keep"),
            help="Only with result. stop: the workflow stops too. keep: it goes on.",
        ),
        FormField(
            NOTIFY,
            "Post the result to the conversation",
            FieldType.SELECT,
            default="off",
            options=("off", "on"),
            help="on: when the agent does not wait, or stopped waiting, the conversation gets a message when the "
            "workflow ends. No AI writes it.",
        ),
        FormField(
            NOTIFY_TEXT,
            "Text of that message",
            FieldType.TEXT,
            required=False,
            placeholder="Your refund is ready: {{refund}}",
            help="{{name}} is the End step's output of that name. Empty: every output on its own line.",
        ),
        FormField(
            NOTIFY_FAILED_TEXT,
            "Text when the workflow did not succeed",
            FieldType.TEXT,
            required=False,
            default=DEFAULT_FAILED_TEXT,
        ),
    )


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
            description=_description(record, RESULT_GUIDANCE if _waits(context) else STARTED_GUIDANCE),
            parameters=_parameters(record),
            invoke=invoke,
            label=record.label,
            repeatable=True,
            waits=_waits(context),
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
        report = _report(context, chat)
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
                    report=None if _waits(context) else report,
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
        if _waits(context):
            return self._result(context, run_id, call, report)
        return _going_on("started", run_id, STARTED_GUIDANCE, report)

    def _result(
        self, context: ToolContext, run_id: WorkflowRunId, call: ToolCall, report: Report | None
    ) -> ToolOutcome:
        """The run's outputs when it ended; otherwise wait, unless the wait is already over."""
        too_late = call.answer is not None and call.answer.timed_out
        if too_late and report and self.workflows.report_for_agent(context.workspace_id, run_id, report):
            return _going_on("running", run_id, STILL_RUNNING, report)  # it tells the conversation, not the model
        found = self.workflows.result_for_agent(context.workspace_id, run_id)
        if found is None or found.status in TERMINAL:
            return _ended(found)
        if too_late:
            return _going_on("running", run_id, STILL_RUNNING, None)
        seconds = int(float(context.settings.get(WAIT_SECONDS) or SUGGESTED_WAIT_SECONDS))
        return ToolOutcome(wait=WorkflowWait(run_id, seconds, context.settings.get(ON_STOP) != "keep"))


def _ended(found: AgentResult | None) -> ToolOutcome:
    if found is None:
        return ToolOutcome.error(ToolErrorCode.WORKFLOW_FAILED, "The job is gone, so its result cannot be read.")
    if found.status is WorkflowRunStatus.SUCCEEDED:
        result = {"status": "succeeded", "outputs": found.outputs}
        return ToolOutcome.ok(json.dumps(result, ensure_ascii=False, default=str))
    if found.status is WorkflowRunStatus.STOPPED:
        return ToolOutcome.error(ToolErrorCode.WORKFLOW_STOPPED, "The job was stopped before it finished.")
    why = f" Reason: {found.message}" if found.message else ""
    return ToolOutcome.error(ToolErrorCode.WORKFLOW_FAILED, f"The job did not succeed.{why}")


def tool_name(label: str) -> str:
    return model_safe_name(f"{TOOL_NAME_START}{identifier_from(label)}")


def _checked(label: str, description: str) -> tuple[str, str]:
    label, description = label.strip(), description.strip()
    if not label or not description:
        raise WorkflowToolInvalidError("The name and the description are required.")
    return label, description


def _report(context: ToolContext, chat: CallingChat) -> Report | None:
    """What to tell the conversation later; None when the admin did not ask for it or nobody sees one."""
    if context.settings.get(NOTIFY) != "on" or chat.conversation is None:
        return None
    text, failed = context.settings.get(NOTIFY_TEXT, ""), context.settings.get(NOTIFY_FAILED_TEXT, "")
    return Report(chat.conversation[1], text, failed)


def _going_on(status: str, run_id: WorkflowRunId, note: str, report: Report | None) -> ToolOutcome:
    note = f"{note} {WILL_REPORT}" if report else note
    return ToolOutcome.ok(json.dumps({"status": status, "run_id": str(run_id), "note": note}))


def _waits(context: ToolContext) -> bool:
    return context.settings.get(REPLY) == RESULT


def _description(record: WorkflowToolRecord, guidance: str = STARTED_GUIDANCE) -> str:
    return f"{record.description}\n\n{guidance}"


def _parameters(record: WorkflowToolRecord) -> dict[str, Any]:
    return {**(record.inputs or NO_ARGUMENTS), "additionalProperties": False}
