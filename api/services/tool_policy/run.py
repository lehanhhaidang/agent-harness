"""The toolset of one run (spec P3-06, items 7 and 9)."""

from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from domain.tools.policy import CallPolicy, combined
from enums.tool_policy import ToolMode
from enums.tools import ToolErrorCode, ToolSource
from libs.rate_limits import UNLIMITED, RateLimiter, RateRule, effective_limit
from services.chat.contracts import RunRecord, RunTool, RunToolset, ToolCall, ToolNotice, ToolOutcome
from services.mcp.run import McpToolService
from services.retrieval.contracts import Requester
from services.tool_policy.contracts import AttachedTool
from services.tool_policy.service import ToolPolicyService, current_definition, unavailable_reason
from services.tools.contracts import ToolContext, ToolsError

WINDOW_SECONDS = 60
MCP_UNAVAILABLE = "mcp_unavailable"
INVALID_SETTINGS = "invalid_settings"

type Granted = tuple[AttachedTool, CallPolicy]


@dataclass(frozen=True, slots=True)
class RunToolsetService:
    """Implements `RunToolsets`.

    Invariants:
    - The model is never told about a tool that is disabled, not attached, or blocked for every one of the
      caller's roles; the roles are those stored with the run.
    - A tool that cannot run is left out and noted; it never fails the run.
    """

    policy: ToolPolicyService
    mcp: McpToolService
    limiter: RateLimiter

    @contextmanager
    def open(self, run: RunRecord, requester: Requester) -> Generator[RunToolset]:
        """MCP sessions stay open until the context closes."""
        granted = self._granted(run)
        if not granted:
            yield RunToolset()
            return
        usable, notices = self._usable(run, granted)
        tools = self._local_tools(run, requester, usable, notices)
        remote = {a.tool: (a, p) for a, p in usable if a.source is ToolSource.MCP}
        with self.mcp.open_run(run.owner.workspace_id, remote.keys()) as served:
            for name, (attached, policy) in remote.items():
                if name in served.tools:
                    tools.append(self._governed(served.tools[name], attached, policy, run))
            notices.extend(ToolNotice(MCP_UNAVAILABLE, server) for server in served.unavailable)
            saved = self.policy.store.max_tool_calls(run.owner.workspace_id, run.owner.app_id)
            yield RunToolset(tuple(tools), tuple(notices), saved)

    def _granted(self, run: RunRecord) -> list[Granted]:
        attachments = self.policy.store.list(run.owner.workspace_id, run.owner.app_id)
        judged = (
            (a, combined(a.modes[role] for role in run.role_ids if role in a.modes)) for a in attachments if a.enabled
        )
        return [(a, p) for a, p in judged if p.mode is not ToolMode.BLOCKED]

    def _usable(self, run: RunRecord, granted: list[Granted]) -> tuple[list[Granted], list[ToolNotice]]:
        workspace_id = run.owner.workspace_id
        definitions = {d.name: d for d in self.policy.tools.definitions(workspace_id)}
        unconfigured = self.policy.tools.unconfigured_plugins(workspace_id)
        usable: list[Granted] = []
        notices: list[ToolNotice] = []
        for attached, policy in granted:
            reason = unavailable_reason(attached, current_definition(attached, definitions), unconfigured)
            if reason is None:
                usable.append((attached, policy))
            else:
                notices.append(ToolNotice(reason, attached.tool))
        return usable, notices

    def _local_tools(
        self, run: RunRecord, requester: Requester, usable: list[Granted], notices: list[ToolNotice]
    ) -> list[RunTool]:
        """Every usable tool that needs no session; one whose settings no longer fit is noted instead."""
        context = ToolContext(run.owner.workspace_id, run.owner.app_id, requester, run.run_id)
        tools: list[RunTool] = []
        for attached, policy in usable:
            if attached.source is ToolSource.MCP:
                continue
            try:
                tool = self.policy.tools.run_tool(attached.tool, self.policy.settings_of(attached), context)
            except ToolsError:
                notices.append(ToolNotice(INVALID_SETTINGS, attached.tool))
                continue
            tools.append(self._governed(tool, attached, policy, run))
        return tools

    def _governed(self, tool: RunTool, attached: AttachedTool, policy: CallPolicy, run: RunRecord) -> RunTool:
        """`tool` with the attachment's timeout, rate limit, and approval rule."""
        needs_approval: Callable[[Mapping[str, Any]], bool] | None = None
        if policy.mode is ToolMode.APPROVAL:
            needs_approval = policy.needs_approval
        limit = effective_limit(attached.calls_per_minute, UNLIMITED, self.policy.limits.calls_per_minute)
        invoke = tool.invoke if limit == UNLIMITED else self._limited(tool, limit, attached, run)
        timeout = attached.timeout_seconds or tool.timeout_seconds
        return replace(tool, invoke=invoke, timeout_seconds=timeout, needs_approval=needs_approval)

    def _limited(
        self, tool: RunTool, limit: int, attached: AttachedTool, run: RunRecord
    ) -> Callable[[ToolCall], ToolOutcome]:
        key = f"ratelimit:{run.owner.workspace_id}:tool:{attached.id}:{run.owner.end_user_id}"

        def invoke(call: ToolCall) -> ToolOutcome:
            decision = self.limiter.hit([RateRule(key, limit, WINDOW_SECONDS)])
            if not decision.allowed:
                wait = f"It can be used again in {decision.retry_after_seconds} seconds; tell the user."
                return ToolOutcome.error(ToolErrorCode.TOOL_RATE_LIMITED, f"This tool was used too often. {wait}")
            return tool.invoke(call)

        return invoke
