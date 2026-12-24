"""An MCP server over Streamable HTTP (spec W10-09): the workflows an API key may call, as tools.

Invariants:
- Stateless: every request carries the key and stands alone, so any API process can answer it.
- What goes wrong in a call is a tool result with `isError`, so the calling model can read it. Only admission fails
  as HTTP.
"""

import json
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from controllers.v1.chat import ApiCallerDep
from controllers.v1.workflows import body_of, finished_or_latest
from enums.workflows import RunTrigger
from extensions.application_services import ApplicationServices
from libs.rate_limits import RateLimitedError, TooManyActiveRunsError
from services.api_keys.service import ApiCaller
from services.tools.workflow_api import CallRequest, CallState
from services.workflows.contracts import WorkflowsError
from services.workflows.run_contracts import RunNotFoundError, WorkflowRunId

router = APIRouter(tags=["v1"])
READ_RUN = "get_workflow_run"
LATER = f"The workflow is still running. Read its result later with the tool {READ_RUN} and this run_id."
READ_RUN_TOOL = types.Tool(
    name=READ_RUN,
    description="Reads a workflow run started earlier: its status, and its outputs once it succeeded.",
    inputSchema={
        "type": "object",
        "properties": {"run_id": {"type": "string", "format": "uuid"}},
        "required": ["run_id"],
        "additionalProperties": False,
    },
    annotations=types.ToolAnnotations(readOnlyHint=True),
)


def build_mcp_sessions(name: str, version: str) -> StreamableHTTPSessionManager:
    """The protocol side. Its `run()` must be open while the app serves, and can be opened only once."""
    server: Server = Server(name, version=version)

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        services, api = _call_context(server)
        offered = await run_in_threadpool(services.workflow_api.offered, api)
        tools = [
            types.Tool(name=w.name, title=w.label, description=w.description, inputSchema=dict(w.inputs))
            for w in offered
        ]
        return [*tools, READ_RUN_TOOL]

    # The workflow checks its own inputs; checking here too would list the tools again on every call.
    @server.call_tool(validate_input=False)
    async def call_tool(tool: str, arguments: dict[str, Any]) -> types.CallToolResult:
        services, api = _call_context(server)
        try:
            return _result(await _called(services, api, tool, arguments))
        except (WorkflowsError, RateLimitedError, TooManyActiveRunsError) as error:
            return _failure(error.message)

    return StreamableHTTPSessionManager(server, json_response=True, stateless=True)


async def _called(services: ApplicationServices, api: ApiCaller, tool: str, arguments: dict[str, Any]) -> CallState:
    if tool == READ_RUN:
        return await run_in_threadpool(services.workflow_api.state, api, _run_id(arguments))
    request = CallRequest(tool, arguments, RunTrigger.MCP)
    return await finished_or_latest(services, api, await run_in_threadpool(services.workflow_api.start, api, request))


def _run_id(arguments: dict[str, Any]) -> WorkflowRunId:
    try:
        return WorkflowRunId(UUID(str(arguments.get("run_id"))))
    except ValueError as error:
        raise RunNotFoundError from error


def _call_context(server: Server) -> tuple[ApplicationServices, ApiCaller]:
    request = server.request_context.request
    if not isinstance(request, Request):
        raise RuntimeError("an MCP call reached the server outside HTTP")
    return request.app.state.services, request.state.api_caller


def _result(state: CallState) -> types.CallToolResult:
    if state.error is not None:
        return _failure(state.error[1])
    shown = body_of(state).model_dump(mode="json", exclude={"error"})
    texts = [json.dumps(shown, ensure_ascii=False), *([] if state.ended else [LATER])]
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n\n".join(reversed(texts)))], structuredContent=shown
    )


def _failure(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=message)], isError=True)


class _McpResponse(Response):
    """Hands the request, whose body nobody read yet, to the protocol side."""

    def __init__(self, sessions: StreamableHTTPSessionManager) -> None:
        super().__init__()
        self._sessions = sessions

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._sessions.handle_request(scope, receive, send)


@router.post("/v1/mcp", response_class=Response)
async def v1_mcp(
    request: Request, api: ApiCallerDep, origin: Annotated[str | None, Header(include_in_schema=False)] = None
) -> Response:
    """MCP over Streamable HTTP, without sessions: `tools/list` and `tools/call` for this key's workflows. Requests
    from a web page are refused, because a page must not hold a key."""
    if origin is not None:
        refused = {"code": "origin_not_allowed", "message": "Call this from a server, not from a web page."}
        return JSONResponse(refused, status.HTTP_403_FORBIDDEN)
    request.state.api_caller = api
    return _McpResponse(request.app.state.mcp_sessions)
