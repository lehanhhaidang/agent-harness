"""Apps as tools (spec P3-04, items 9-12): one app of the workspace answers questions for another.

Invariants:
- A called app runs as the admin's `run_as_role` only, never with the end user's own roles, and sees
  only the `question` argument (item 12).
- A call never reaches an app already in the chain of calling runs (`app_tool_loop`), nor nests deeper
  than the depth limit (`app_tool_depth_exceeded`). The chain is read back from stored runs, not
  carried in memory.
- Each call is a fresh conversation on the called app's hidden `app_tool` deployment, stored linked to
  the calling run (item 10).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, NewType, Protocol
from uuid import UUID

from domain.tools.naming import SEPARATOR, identifier_from, model_safe_name
from enums.chat import MessageStatus
from enums.tools import ToolErrorCode, ToolSource
from libs.caller import AdminCaller, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from services.admin_tools.contracts import AdminToolUse
from services.chat.contracts import (
    NestedAnswer,
    NestedRun,
    Owner,
    RunId,
    RunTool,
    ToolCall,
    ToolOutcome,
)
from services.tools.contracts import ToolContext, ToolDefinition, ToolHints, ToolsError

AppToolId = NewType("AppToolId", UUID)
APP_PREFIX = "app"
QUESTION_GUIDANCE = (
    "Ask one complete question that stands on its own: the other assistant sees nothing of this "
    "conversation, so name the people, things, and dates it is about instead of words like 'it' or 'that'."
)
PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {"question": {"type": "string", "minLength": 1, "description": QUESTION_GUIDANCE}},
    "required": ["question"],
    "additionalProperties": False,
}
MAX_QUESTION_CHARS = 4_000


@dataclass(frozen=True, slots=True)
class AppToolRecord:
    id: AppToolId
    workspace_id: WorkspaceId
    app_id: AppId
    app_name: str
    run_as_role_id: RoleId
    role_name: str
    deployment_id: DeploymentId
    end_user_id: EndUserId
    name: str
    """The tool name: `app__<identifier>`."""
    label: str
    description: str


@dataclass(frozen=True, slots=True)
class AppToolInput:
    app_id: AppId
    run_as_role_id: RoleId
    label: str
    description: str


class AppHasAdminToolsError(ToolsError):
    """An app with admin tools cannot be called as a tool by another app (spec P4-02, item 6)."""

    message = "This app has admin tools, so it stays in the Admin UI. Detach its admin tools first."


class AppToolNotFoundError(ToolsError):
    message = "This app tool does not exist."


class AppToolInvalidError(ToolsError):
    message = "The app or the role does not exist in this workspace, or the role is not one of the app's roles."


class AppToolStore(Protocol):
    """Every method is scoped to one workspace."""

    def list(self, workspace_id: WorkspaceId) -> list[AppToolRecord]: ...

    def get(self, workspace_id: WorkspaceId, tool_id: AppToolId) -> AppToolRecord:
        """Raises `AppToolNotFoundError`."""
        ...

    def create(self, workspace_id: WorkspaceId, name: str, data: AppToolInput, code: str) -> AppToolRecord:
        """Also creates the hidden `app_tool` deployment and its technical end user, in one transaction.

        Raises `AppToolInvalidError` or `ToolNameTakenError`.
        """
        ...

    def update(self, workspace_id: WorkspaceId, tool_id: AppToolId, name: str, data: AppToolInput) -> AppToolRecord:
        """The app cannot change. Raises `AppToolNotFoundError`, `AppToolInvalidError`, or `ToolNameTakenError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, tool_id: AppToolId) -> None:
        """Deletes the hidden deployment too, with the runs stored on it."""
        ...


class NestedChat(Protocol):
    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]: ...

    def run_nested(self, request: NestedRun) -> NestedAnswer: ...


class LateNestedChat:
    """A `NestedChat` given its target once, at startup: the chat runs tools, and an app tool runs the chat."""

    def __init__(self) -> None:
        self._target: NestedChat | None = None

    def use(self, target: NestedChat) -> None:
        self._target = target

    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]:
        return self._chat().app_chain(run_id)

    def run_nested(self, request: NestedRun) -> NestedAnswer:
        return self._chat().run_nested(request)

    def _chat(self) -> NestedChat:
        if self._target is None:
            raise RuntimeError("the nested chat was used before startup finished")
        return self._target


@dataclass(frozen=True, slots=True)
class AppToolLimits:
    max_depth: int = 2
    """Nested app calls below the run an end user started."""
    timeout_seconds: float = 300.0
    """One call runs a whole chat run, so it gets the run timeout instead of the per-tool one."""


@dataclass(frozen=True, slots=True)
class AppToolService:
    store: AppToolStore
    chat: NestedChat
    new_code: Callable[[], str]
    """A random, URL-safe code for the hidden deployment."""
    limits: AppToolLimits = AppToolLimits()
    admin_tools: AdminToolUse | None = None
    """Refuses exposing an app that has admin tools; None checks nothing (no admin tools exist)."""

    def list_tools(self, caller: AdminCaller) -> list[AppToolRecord]:
        return self.store.list(caller.workspace_id)

    def get(self, caller: AdminCaller, tool_id: AppToolId) -> AppToolRecord:
        return self.store.get(caller.workspace_id, tool_id)

    def create(self, caller: AdminCaller, data: AppToolInput) -> AppToolRecord:
        """Raises `AppToolInvalidError`, `ToolNameTakenError`, or `AppHasAdminToolsError`."""
        self._not_admin(caller, data.app_id)
        return self.store.create(caller.workspace_id, tool_name(data.label), _checked(data), self.new_code())

    def update(self, caller: AdminCaller, tool_id: AppToolId, data: AppToolInput) -> AppToolRecord:
        self._not_admin(caller, data.app_id)
        return self.store.update(caller.workspace_id, tool_id, tool_name(data.label), _checked(data))

    def _not_admin(self, caller: AdminCaller, app_id: AppId) -> None:
        if self.admin_tools is not None and self.admin_tools.has_admin_tools(caller.workspace_id, app_id):
            raise AppHasAdminToolsError

    def delete(self, caller: AdminCaller, tool_id: AppToolId) -> None:
        self.store.delete(caller.workspace_id, tool_id)

    def definitions(self, workspace_id: WorkspaceId) -> Sequence[ToolDefinition]:
        return [
            ToolDefinition(
                name=r.name,
                description=_description(r),
                parameters=PARAMETERS,
                source=ToolSource.APP,
                plugin=str(r.id),
                hints=ToolHints(),
            )
            for r in self.store.list(workspace_id)
        ]

    def run_tool(self, tool: str, context: ToolContext) -> RunTool | None:
        """The app tool named `tool` for one run, or None when the workspace has none by that name."""
        record = next((r for r in self.store.list(context.workspace_id) if r.name == tool), None)
        if record is None:
            return None

        def invoke(call: ToolCall) -> ToolOutcome:
            return self._call(record, context, call)

        return RunTool(
            name=record.name,
            description=_description(record),
            parameters=PARAMETERS,
            invoke=invoke,
            timeout_seconds=self.limits.timeout_seconds,
        )

    def _call(self, record: AppToolRecord, context: ToolContext, call: ToolCall) -> ToolOutcome:
        question = str(call.arguments.get("question") or "").strip()
        if not question or len(question) > MAX_QUESTION_CHARS or set(call.arguments) - {"question"}:
            return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, "Give one argument, `question`, as text.")
        chain = self.chat.app_chain(RunId(context.run_id)) or (context.app_id,)
        if record.app_id in chain:
            return ToolOutcome.error(
                ToolErrorCode.APP_TOOL_LOOP, f"{record.app_name} is already answering in this chain of calls."
            )
        if len(chain) > self.limits.max_depth:
            return ToolOutcome.error(
                ToolErrorCode.APP_TOOL_DEPTH_EXCEEDED, "Apps are already nested as deep as this workspace allows."
            )
        answer = self.chat.run_nested(
            NestedRun(
                owner=Owner(record.workspace_id, record.app_id, record.deployment_id, record.end_user_id),
                role=record.role_name,
                role_ids=(record.run_as_role_id,),
                question=question,
                parent_run_id=RunId(context.run_id),
            )
        )
        return _outcome(record, answer)


def tool_name(label: str) -> str:
    return model_safe_name(f"{APP_PREFIX}{SEPARATOR}{identifier_from(label)}")


def _checked(data: AppToolInput) -> AppToolInput:
    if not data.label.strip() or not data.description.strip():
        raise AppToolInvalidError("The name and the description are required.")
    return data


def _description(record: AppToolRecord) -> str:
    return f"{record.description}\n\n{QUESTION_GUIDANCE}"


def _outcome(record: AppToolRecord, answer: NestedAnswer) -> ToolOutcome:
    if answer.status is not MessageStatus.SUCCEEDED:
        reason = answer.error_code or answer.status.value
        return ToolOutcome.error(ToolErrorCode.APP_TOOL_FAILED, f"{record.app_name} could not answer ({reason}).")
    if not answer.sources:
        return ToolOutcome.ok(answer.answer)
    titles = list(dict.fromkeys(_title(s.document_name, s.page) for s in answer.sources))
    listed = "\n".join(f"{n}. {title}" for n, title in enumerate(titles, start=1))
    return ToolOutcome.ok(f"{answer.answer}\n\nSources:\n{listed}")


def _title(document: str, page: int | None) -> str:
    return f"{document}, page {page}" if page is not None else document
