"""The toolset of one run (spec P3-06, items 7 and 9)."""

from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from domain.tools.policy import CallPolicy
from enums.deployments import DeploymentKind
from enums.tool_policy import ToolApprover, ToolMode
from enums.tools import AdminToolGroup, ToolErrorCode, ToolSource
from libs.rate_limits import (
    RATE_LIMIT_WINDOW_SECONDS,
    UNLIMITED,
    RateLimiter,
    RateRule,
    effective_limit,
    rate_limit_key,
)
from services.admin_tools.contracts import ADMIN_DEPLOYMENTS, ASK_BEFORE_CHANGING, AdminChannels
from services.chat.contracts import ApprovalTerms, RunRecord, RunTool, RunToolset, ToolCall, ToolNotice, ToolOutcome
from services.mcp.run import McpToolService
from services.retrieval.contracts import Requester
from services.tool_calls.ledger import ToolLedger
from services.tool_policy.contracts import AttachedTool
from services.tool_policy.service import ToolPolicyService, approval_terms, current_definition, unavailable_reason
from services.tools.contracts import ToolContext, ToolsError

MCP_UNAVAILABLE = "mcp_unavailable"
INVALID_SETTINGS = "invalid_settings"
ADMIN_CONSOLE_ONLY = "admin_tool_console_only"

type Granted = tuple[AttachedTool, CallPolicy]


@dataclass(frozen=True, slots=True)
class RunToolsetService:
    """Implements `RunToolsets`.

    Invariants:
    - The model is never told about a tool that is disabled, not attached, or blocked.
    - A tool that cannot run is left out and noted; it never fails the run.
    - Every call goes through the ledger, which makes it at most once and audits it.
    - Admin tools are offered only to runs that came through an admin channel (`console` or `playground`), and
      their calls are confirmed by the person chatting as their group requires (spec P4-02, items 2-4 and 7).
    """

    policy: ToolPolicyService
    mcp: McpToolService
    limiter: RateLimiter
    ledger: ToolLedger
    channels: AdminChannels | None = None
    """None: no run is an admin channel, so no admin tool is ever offered."""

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
            shown = self.policy.store.shows_activity(run.owner.workspace_id, run.owner.app_id)
            yield RunToolset(tuple(tools), tuple(notices), saved, shown)

    def _granted(self, run: RunRecord) -> list[Granted]:
        attachments = self.policy.store.list(run.owner.workspace_id, run.owner.app_id)
        return [(a, a.policy) for a in attachments if a.enabled and a.policy.mode is not ToolMode.BLOCKED]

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
        admin_channel = self._admin_channel(run)
        tools: list[RunTool] = []
        for attached, policy in usable:
            if attached.source is ToolSource.MCP:
                continue
            if attached.source is ToolSource.WORKFLOW and self._deployment_kind(run) is DeploymentKind.EVALUATION:
                continue  # scoring an agent must not start real work (spec W10-02)
            try:
                tool = self.policy.tools.run_tool(attached.tool, self.policy.settings_of(attached), context)
            except ToolsError:
                notices.append(ToolNotice(INVALID_SETTINGS, attached.tool))
                continue
            if tool.admin is not None and not admin_channel:
                notices.append(ToolNotice(ADMIN_CONSOLE_ONLY, attached.tool))
                continue
            if tool.asks is not None and self._nobody_chats(run):
                continue  # a workflow asks people with an Ask-a-person node (spec P4-05)
            tools.append(self._governed(tool, attached, policy, run))
        return tools

    def _nobody_chats(self, run: RunRecord) -> bool:
        return self._deployment_kind(run) in (DeploymentKind.WORKFLOW, DeploymentKind.EVALUATION)

    def _no_end_user_approval(self, run: RunRecord) -> bool:
        """Workflows and external messaging channels never ask end users to approve tool calls (specs P4-05, P4-08)."""
        return self._deployment_kind(run) in (DeploymentKind.WORKFLOW, DeploymentKind.CHANNEL)

    def _deployment_kind(self, run: RunRecord) -> DeploymentKind | None:
        if self.channels is None:
            return None
        return self.channels.deployment_kind(run.owner.workspace_id, run.owner.deployment_id)

    def _admin_channel(self, run: RunRecord) -> bool:
        return self._deployment_kind(run) in ADMIN_DEPLOYMENTS

    def _confirmation(
        self, tool: RunTool, attached: AttachedTool, policy: CallPolicy
    ) -> tuple[Callable[[Mapping[str, Any]], bool] | None, ApprovalTerms | None]:
        """When an admin tool asks the person chatting first: its group decides, never another approver."""
        limits = self.policy.limits
        seconds = attached.approval_timeout_seconds or limits.end_user_approval_timeout_seconds
        terms = ApprovalTerms(ToolApprover.END_USER, min(seconds, limits.max_approval_timeout_seconds))
        always = policy.mode is ToolMode.APPROVAL or tool.admin is AdminToolGroup.SENSITIVE
        if tool.admin is AdminToolGroup.CHANGE:
            always = always or self.policy.settings_of(attached).get(ASK_BEFORE_CHANGING, "true") != "false"
        if tool.admin is AdminToolGroup.FORM or not always:
            return None, None
        return (lambda _: True), terms

    def _governed(self, tool: RunTool, attached: AttachedTool, policy: CallPolicy, run: RunRecord) -> RunTool:
        """`tool` with the attachment's timeouts (a question waits as an end-user approval), rate limit, and
        approval rule."""
        needs_approval: Callable[[Mapping[str, Any]], bool] | None = None
        terms: ApprovalTerms | None = None
        if tool.admin is not None:
            needs_approval, terms = self._confirmation(tool, attached, policy)
        elif policy.mode is ToolMode.APPROVAL:
            needs_approval, terms = policy.needs_approval, approval_terms(attached, self.policy.limits)
            if terms.approver is ToolApprover.END_USER and self._no_end_user_approval(run):
                terms = replace(terms, approver=ToolApprover.ADMIN)  # workflows and channels fall back to admin
        limit = effective_limit(attached.calls_per_minute, UNLIMITED, self.policy.limits.calls_per_minute)
        admit = self._admission(limit, attached, run)

        def invoke(call: ToolCall) -> ToolOutcome:
            return self.ledger.invoke(tool, call, run, admit)

        timeout = attached.timeout_seconds or tool.timeout_seconds
        limits = self.policy.limits
        asked = attached.approval_timeout_seconds or limits.end_user_approval_timeout_seconds
        return replace(
            tool,
            invoke=invoke,
            timeout_seconds=timeout,
            needs_approval=needs_approval,
            approval=terms,
            label=attached.display_label or tool.label,
            ask_timeout_seconds=min(asked, limits.max_approval_timeout_seconds),
        )

    def _admission(self, limit: int, attached: AttachedTool, run: RunRecord) -> Callable[[], ToolOutcome | None]:
        key = rate_limit_key(run.owner.workspace_id, "tool", attached.id, run.owner.end_user_id)

        def admit() -> ToolOutcome | None:
            if limit == UNLIMITED:
                return None
            decision = self.limiter.hit([RateRule(key, limit, RATE_LIMIT_WINDOW_SECONDS)])
            if decision.allowed:
                return None
            wait = f"It can be used again in {decision.retry_after_seconds} seconds; tell the user."
            return ToolOutcome.error(ToolErrorCode.TOOL_RATE_LIMITED, f"This tool was used too often. {wait}")

        return admit
