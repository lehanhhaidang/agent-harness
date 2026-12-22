"""Approved MCP tools for runs (spec P3-03, items 5-7)."""

import logging
from collections.abc import Callable, Collection, Generator, Mapping, Sequence
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass, field

from domain.tools.mcp_pinning import definition_hash
from domain.tools.naming import prefixed
from enums.mcp import McpToolStatus
from enums.tools import ToolErrorCode, ToolSource
from libs.caller import WorkspaceId
from services.chat.contracts import RunTool, ToolCall, ToolOutcome
from services.mcp.connections import McpConnections
from services.mcp.contracts import (
    McpConnectionError,
    McpNeedsAuthError,
    McpServerNotFoundError,
    McpServerRecord,
    McpSession,
    McpToolRecord,
)
from services.tools.contracts import ToolContext, ToolDefinition

logger = logging.getLogger(__name__)

TOOL_ERROR = ToolErrorCode.TOOL_ERROR
MAX_TITLE_CHARS = 100
NOT_AVAILABLE = "This tool is not available right now. Tell the user."


@dataclass(frozen=True, slots=True)
class McpRunTools:
    """MCP tools of one run; they stop working when the run's context closes."""

    tools: Mapping[str, RunTool] = field(default_factory=dict)
    """Tool name → tool, only those whose definition still matches the approved one."""
    unavailable: tuple[str, ...] = ()
    """Identifiers of servers left out: unreachable, or waiting for a sign-in (`mcp_unavailable`)."""


@dataclass(frozen=True, slots=True)
class McpToolService:
    """`CustomTools` for MCP, plus `open_run`, which shares one session per server across a run.

    Invariant: before a tool can be called, the server's `tools/list` was read in the same session and the
    tool's definition hashed to the approved hash. `list_changed` notifications are not relied on.
    """

    connections: McpConnections

    def definitions(self, workspace_id: WorkspaceId) -> Sequence[ToolDefinition]:
        return [
            ToolDefinition(
                name=prefixed(server.identifier, tool.name),
                description=_description(tool),
                parameters=_parameters(tool),
                source=ToolSource.MCP,
                plugin=str(server.id),
                hints=tool.hints,
            )
            for server in self.connections.store.list(workspace_id)
            for tool in server.tools
            if tool.status is McpToolStatus.APPROVED
        ]

    def run_tool(self, tool: str, context: ToolContext) -> RunTool | None:
        """One approved tool with a session of its own per call, for use outside a chat run."""
        for server in self.connections.store.list(context.workspace_id):
            found = _approved(server, {tool})
            if tool in found:
                return self._single(server, found[tool], tool)
        return None

    @contextmanager
    def open_run(self, workspace_id: WorkspaceId, names: Collection[str]) -> Generator[McpRunTools]:
        """The approved tools among `names`, with one session per server kept open until the context closes.

        A server that cannot be used is left out and named in `unavailable`; it never fails the run.
        """
        tools: dict[str, RunTool] = {}
        unavailable: list[str] = []
        with ExitStack() as stack:
            for server in self.connections.store.list(workspace_id):
                if not _approved(server, names):
                    continue
                offered = self._offered(stack, server, names)
                if offered is None:
                    unavailable.append(server.identifier)
                else:
                    tools.update(offered)
            yield McpRunTools(tools, tuple(unavailable))

    # ---------- helpers ----------

    def _offered(self, stack: ExitStack, server: McpServerRecord, names: Collection[str]) -> dict[str, RunTool] | None:
        """The server's wanted tools after the pin check, or None when it cannot be used."""
        try:
            session = stack.enter_context(self.connections.session(server))
            checked = self._checked(server, session)
            if server.failed_runs:
                self._record(server, ok=True)
        except McpNeedsAuthError:
            logger.warning("MCP server %s needs an admin to sign in", server.id)
            return None
        except McpServerNotFoundError:
            return None  # an admin deleted it after the run read the list
        except McpConnectionError as error:
            logger.warning("MCP server %s could not be used: %s", server.id, error.failure.value)
            with suppress(McpServerNotFoundError):
                self._record(server, ok=False)
            return None
        return {
            name: RunTool(
                name=name,
                description=_description(tool),
                parameters=_parameters(tool),
                invoke=_invoker(session, tool.name),
                timeout_seconds=server.timeout_seconds,
                label=_title(tool),
            )
            for name, tool in _approved(checked, names).items()
        }

    def _checked(self, server: McpServerRecord, session: McpSession) -> McpServerRecord:
        """The server after comparing its current tools with the stored ones; differences are saved."""
        definitions = session.list_tools()
        listed = {str(d["name"]): definition_hash(d) for d in definitions}
        stored = {t.name: t.definition_hash for t in server.tools if t.status is not McpToolStatus.REMOVED}
        if listed == stored:
            return server
        updated = self.connections.store.apply_listing(server.workspace_id, server.id, definitions)
        for tool in updated.tools:
            if tool.status is McpToolStatus.CHANGED:
                logger.warning("MCP tool %s of server %s changed and is blocked until approved", tool.name, server.id)
        return updated

    def _single(self, server: McpServerRecord, tool: McpToolRecord, name: str) -> RunTool:
        def invoke(call: ToolCall) -> ToolOutcome:
            with self.open_run(server.workspace_id, {name}) as run:
                offered = run.tools.get(name)
                return offered.invoke(call) if offered else ToolOutcome.error(TOOL_ERROR, NOT_AVAILABLE)

        return RunTool(
            name=name,
            description=_description(tool),
            parameters=_parameters(tool),
            invoke=invoke,
            timeout_seconds=server.timeout_seconds,
            label=_title(tool),
        )

    def _record(self, server: McpServerRecord, *, ok: bool) -> None:
        limit = self.connections.limits.failed_runs_before_unreachable
        self.connections.store.record_run(server.workspace_id, server.id, ok, limit)


def _approved(server: McpServerRecord, names: Collection[str]) -> dict[str, McpToolRecord]:
    """Wanted tools by name. The approval is re-checked against the stored definition's hash."""
    found: dict[str, McpToolRecord] = {}
    for tool in server.tools:
        name = prefixed(server.identifier, tool.name)
        if name in names and tool.status is McpToolStatus.APPROVED and tool.definition_hash == tool.approved_hash:
            found.setdefault(name, tool)
    return found


def _invoker(session: McpSession, tool: str) -> Callable[[ToolCall], ToolOutcome]:
    def invoke(call: ToolCall) -> ToolOutcome:
        return session.call(tool, call.arguments)

    return invoke


def _title(tool: McpToolRecord) -> str | None:
    """The server's name for people. An admin approved it together with the rest of the definition."""
    annotations = tool.definition.get("annotations")
    title = tool.definition.get("title") or (annotations.get("title") if isinstance(annotations, Mapping) else None)
    return " ".join(str(title).split())[:MAX_TITLE_CHARS] or None if title else None


def _description(tool: McpToolRecord) -> str:
    return str(tool.definition.get("description") or tool.definition.get("title") or tool.name)


def _parameters(tool: McpToolRecord) -> Mapping[str, object]:
    return tool.definition.get("inputSchema") or {"type": "object", "properties": {}}
