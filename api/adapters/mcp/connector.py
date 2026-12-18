"""`McpConnector` on the official MCP SDK (spec P3-03, items 1, 5-7).

The SDK is async and our tools are called from threads, so each session runs on an event loop in its own
thread (anyio's blocking portal) until the context closes.

Invariants: every request goes through a client of the guarded `OutboundHttp` and redirects are not followed,
so headers and tokens reach only the admin's URL; one response is read up to `max_response_bytes`.
"""

import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Generator, Mapping
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta
from typing import Any

import httpx
from anyio.from_thread import BlockingPortal, start_blocking_portal
from mcp import ClientSession, McpError
from mcp.client.auth.utils import extract_field_from_www_auth, extract_scope_from_www_auth
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ContentBlock, Implementation, TextContent, Tool

from enums.mcp import McpFailure
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from services.chat.contracts import ToolOutcome
from services.mcp.contracts import McpConnectionError, McpSession, McpTarget

logger = logging.getLogger(__name__)

DEFAULT_RESPONSE_MAX_BYTES = 10 * 1024 * 1024
TOOL_ERROR = ToolErrorCode.TOOL_ERROR
CLIENT_INFO = Implementation(name="agent-harness", version="0.1")
DEFINITION_FIELDS = ("name", "title", "description", "inputSchema", "outputSchema", "annotations")
MAX_PAGES = 50
MAX_TOOL_NAME = 255


class _ResponseTooLargeError(httpx.ReadError):
    pass


class _CappedStream(httpx.AsyncByteStream):
    def __init__(self, inner: httpx.AsyncByteStream, limit: int) -> None:
        self._inner = inner
        self._limit = limit

    async def __aiter__(self) -> AsyncIterator[bytes]:
        size = 0
        async for chunk in self._inner:
            size += len(chunk)
            if size > self._limit:
                raise _ResponseTooLargeError("The server sent more than the response limit.")
            yield chunk

    async def aclose(self) -> None:
        await self._inner.aclose()


class _Watch:
    """Remembers how the server refused a request, which the SDK reports only as a failed message."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self.unauthorized = False
        self.missing_scope: str | None = None

    async def response(self, response: httpx.Response) -> None:
        if response.status_code == 401:
            self.unauthorized = True
        if response.status_code == 403 and extract_field_from_www_auth(response, "error") == "insufficient_scope":
            self.missing_scope = extract_scope_from_www_auth(response) or ""
        if isinstance(response.stream, httpx.AsyncByteStream):
            response.stream = _CappedStream(response.stream, self.max_bytes)


class SdkMcpConnector:
    def __init__(self, outbound: OutboundHttp, max_response_bytes: int = DEFAULT_RESPONSE_MAX_BYTES) -> None:
        self._outbound = outbound
        self._max_response_bytes = max_response_bytes

    @contextmanager
    def open(self, target: McpTarget) -> Generator[McpSession]:
        watch = _Watch(self._max_response_bytes)
        with start_blocking_portal() as portal:
            connection = portal.wrap_async_context_manager(self._connected(target, watch))
            try:
                session = connection.__enter__()
            except Exception as error:
                raise _failure(error, watch) from error
            try:
                yield _SdkSession(portal, session, target, watch)
            finally:
                # Closed without the caller's exception: the SDK would wrap it in an exception group.
                try:
                    connection.__exit__(None, None, None)
                except Exception:
                    logger.debug("Closing an MCP session failed", exc_info=True)

    @asynccontextmanager
    async def _connected(self, target: McpTarget, watch: _Watch) -> AsyncGenerator[ClientSession]:
        async with self._outbound.async_client() as http:
            http.headers.update(target.headers)
            http.follow_redirects = False
            http.event_hooks = {"response": [watch.response]}
            async with (
                streamable_http_client(target.url, http_client=http) as (read, write, _),
                ClientSession(
                    read,
                    write,
                    read_timeout_seconds=timedelta(seconds=target.timeout_seconds),
                    client_info=CLIENT_INFO,
                ) as session,
            ):
                await session.initialize()
                yield session


class _SdkSession:
    def __init__(self, portal: BlockingPortal, session: ClientSession, target: McpTarget, watch: _Watch) -> None:
        self._portal = portal
        self._session = session
        self._target = target
        self._watch = watch

    @property
    def missing_scope(self) -> str | None:
        return self._watch.missing_scope

    def list_tools(self) -> tuple[Mapping[str, Any], ...]:
        try:
            return self._portal.call(self._all_tools)
        except McpConnectionError:
            raise
        except Exception as error:
            raise _failure(error, self._watch) from error

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolOutcome:
        try:
            result = self._portal.call(self._session.call_tool, name, dict(arguments))
        except McpError as error:
            return ToolOutcome.error(TOOL_ERROR, error.error.message)
        except Exception as error:  # noqa: BLE001 - one broken call must not end the run
            return ToolOutcome.error(TOOL_ERROR, _failure(error, self._watch).message)
        return outcome_of(result)

    async def _all_tools(self) -> tuple[Mapping[str, Any], ...]:
        tools: list[Tool] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            page = await self._session.list_tools(cursor)
            tools.extend(page.tools)
            cursor = page.nextCursor
            if not cursor or len(tools) > self._target.max_tools:
                break
        if cursor or len(tools) > self._target.max_tools:
            raise McpConnectionError(
                McpFailure.TOO_MANY_TOOLS, f"The server lists more than {self._target.max_tools} tools."
            )
        if any(len(tool.name) > MAX_TOOL_NAME for tool in tools):
            raise McpConnectionError(McpFailure.HANDSHAKE, "The server lists a tool with a name that is too long.")
        return tuple(_definition(tool) for tool in tools)


def outcome_of(result: CallToolResult) -> ToolOutcome:
    """Text parts joined, structured content as JSON, anything else as a placeholder."""
    text = "\n".join(_text(block) for block in result.content)
    if result.structuredContent is not None and not _same_json(text, result.structuredContent):
        structured = json.dumps(result.structuredContent, ensure_ascii=False)
        text = f"{text}\n{structured}" if text else structured
    return ToolOutcome.error(TOOL_ERROR, text) if result.isError else ToolOutcome.ok(text)


def _text(block: ContentBlock) -> str:
    return block.text if isinstance(block, TextContent) else f"[{block.type} omitted]"


def _same_json(text: str, structured: dict[str, Any]) -> bool:
    """Servers usually repeat structured content as text; it is shown once."""
    try:
        return json.loads(text) == structured
    except ValueError:
        return False


def _definition(tool: Tool) -> dict[str, Any]:
    dumped = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
    return {field: dumped[field] for field in DEFINITION_FIELDS if field in dumped}


def _failure(error: BaseException, watch: _Watch) -> McpConnectionError:
    causes = list(_leaves(error))
    if any(isinstance(c, OutboundRefusedError) for c in causes):
        return McpConnectionError(
            McpFailure.BLOCKED_ADDRESS, "This address is not allowed: it points to a private or internal network."
        )
    if watch.missing_scope is not None:
        return McpConnectionError(
            McpFailure.INSUFFICIENT_SCOPE, "The sign-in lacks a scope the server asks for.", watch.missing_scope
        )
    if watch.unauthorized:
        return McpConnectionError(McpFailure.UNAUTHORIZED, "The server refused the credentials (401).")
    for cause in causes:
        if isinstance(cause, McpError | _ResponseTooLargeError):
            return McpConnectionError(McpFailure.HANDSHAKE, str(cause)[:300])
        if isinstance(cause, httpx.HTTPStatusError):
            return McpConnectionError(McpFailure.HANDSHAKE, f"It answered with status {cause.response.status_code}.")
    return McpConnectionError(McpFailure.HANDSHAKE, "It could not be reached or did not speak MCP.")


def _leaves(error: BaseException) -> Generator[BaseException]:
    """Every exception inside nested groups, with what each was raised from."""
    if isinstance(error, BaseExceptionGroup):
        for inner in error.exceptions:
            yield from _leaves(inner)
        return
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__
