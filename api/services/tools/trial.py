"""An admin tries a tool outside any chat (spec P3-09, item 3).

The call is real: same registry, same outbound checks, the workspace's credentials. Only tools that need no chat run
can be tried: `search_knowledge` needs a caller's roles and an app called as a tool needs a calling run.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from domain.tools.calls import arguments_hash
from enums.audit import AuditAction, AuditActor
from enums.tools import ToolSource
from libs.caller import AdminCaller, AppId
from services.audit.contracts import AuditLog, NewAuditEvent
from services.chat.contracts import ToolCall, ToolOutcome
from services.retrieval.contracts import Requester
from services.tools.contracts import ToolContext, ToolsError, UnknownToolError
from services.tools.service import ToolService

NEEDS_CALLER = frozenset({"search_knowledge"})
NO_APP = AppId(UUID(int=0))
"""Tools that can be tried never read the app; the nil id matches no row if one ever did."""


class ToolNeedsChatError(ToolsError):
    message = "This tool only works in a chat. Try it in the app's own chat."


@dataclass(frozen=True, slots=True)
class ToolTrial:
    arguments: Mapping[str, Any]
    settings: Mapping[str, str] = field(default_factory=dict)
    """For a tool with per-app settings; used for this call only and not stored."""


@dataclass(frozen=True, slots=True)
class TrialResult:
    outcome: ToolOutcome
    latency_ms: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class ToolTrialService:
    tools: ToolService
    audit: AuditLog
    new_id: Callable[[], UUID]
    result_max_chars: int

    def try_tool(self, caller: AdminCaller, tool: str, trial: ToolTrial) -> TrialResult:
        """Make one real call and record it as `tool_call.tested`.

        Raises `UnknownToolError`, `ToolNeedsChatError`, or `InvalidToolSettingsError`; a tool's own failure is a
        result with its error code.
        """
        definition = next((d for d in self.tools.definitions(caller.workspace_id) if d.name == tool), None)
        if definition is None or definition.admin is not None:
            raise UnknownToolError
        if tool in NEEDS_CALLER or definition.source in (ToolSource.APP, ToolSource.WORKFLOW):
            raise ToolNeedsChatError
        call_id = self.new_id()
        context = ToolContext(caller.workspace_id, NO_APP, Requester(), call_id)
        runnable = self.tools.run_tool(tool, trial.settings, context)
        started = time.monotonic()
        error_code: str | None = "tool_error"
        try:
            outcome = runnable.invoke(ToolCall("try", trial.arguments, idempotency_key=f"try:{call_id}"))
            error_code = outcome.error_code
        finally:
            self.audit.record(
                NewAuditEvent(
                    workspace_id=caller.workspace_id,
                    actor=AuditActor.ACCOUNT,
                    actor_id=str(caller.account_id),
                    action=AuditAction.TOOL_CALL_TESTED,
                    tool=tool,
                    arguments=trial.arguments,
                    arguments_hash=arguments_hash(trial.arguments),
                    error_code=error_code,
                )
            )
        text = outcome.text[: self.result_max_chars]
        return TrialResult(
            ToolOutcome(text, outcome.error_code),
            int((time.monotonic() - started) * 1000),
            truncated=len(text) < len(outcome.text),
        )
