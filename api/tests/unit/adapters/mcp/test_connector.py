"""The MCP connector against a real Streamable HTTP server on loopback (spec P3-03, items 1, 6, 7, 10, 12)."""

from collections.abc import Generator

import pytest
from mcp import types

from adapters.mcp.connector import SdkMcpConnector
from enums.mcp import McpFailure
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.mcp.contracts import McpConnectionError, McpTarget
from tests.fakes.mcp import SEARCH, TICKET, LiveMcpServer, live_mcp_server, loopback_outbound


@pytest.fixture(scope="module")
def running() -> Generator[LiveMcpServer]:
    with live_mcp_server() as live:
        yield live


@pytest.fixture
def server(running: LiveMcpServer) -> LiveMcpServer:
    fresh = LiveMcpServer()
    for name in ("tools", "token", "forbid_scope", "headers", "calls", "list_requests", "result"):
        setattr(running, name, getattr(fresh, name))
    return running


def target(server: LiveMcpServer, *, max_tools: int = 100, **headers: str) -> McpTarget:
    return McpTarget(server.url, headers, timeout_seconds=5, max_tools=max_tools)


def connector(server: LiveMcpServer, max_bytes: int = 1_000_000) -> SdkMcpConnector:
    return SdkMcpConnector(loopback_outbound(server.url), max_bytes)


def test_lists_definitions_and_calls_a_tool_with_the_admins_headers(server) -> None:
    with connector(server).open(target(server, **{"x-api-key": "k1"})) as session:
        definitions = session.list_tools()
        outcome = session.call("create_ticket", {"title": "Broken"})

    assert list(definitions) == [TICKET, SEARCH]
    assert outcome.text == "done"
    assert server.calls == [("create_ticket", {"title": "Broken"})]
    assert {h.get("x-api-key") for h in server.headers} == {"k1"}


def test_results_join_text_show_structured_content_and_replace_images(server) -> None:
    server.result = types.CallToolResult(
        content=[
            types.TextContent(type="text", text="one"),
            types.ImageContent(type="image", data="aGk=", mimeType="image/png"),
        ],
        structuredContent={"id": 7},
    )

    with connector(server).open(target(server)) as session:
        outcome = session.call("create_ticket", {"title": "x"})

    assert outcome.text == 'one\n[image omitted]\n{"id": 7}'


def test_an_error_result_is_a_failed_call_with_the_servers_text(server) -> None:
    server.result = types.CallToolResult(content=[types.TextContent(type="text", text="no such queue")], isError=True)

    with connector(server).open(target(server)) as session:
        outcome = session.call("create_ticket", {"title": "x"})

    assert (outcome.error_code, outcome.text) == ("tool_error", "no such queue")


def test_a_refused_token_is_unauthorized(server) -> None:
    server.token = "right"

    with pytest.raises(McpConnectionError) as caught, connector(server).open(target(server, Authorization="Bearer x")):
        pass

    assert caught.value.failure is McpFailure.UNAUTHORIZED


def test_a_missing_scope_is_reported_with_its_name(server) -> None:
    server.forbid_scope = "tickets:write"

    with pytest.raises(McpConnectionError) as caught, connector(server).open(target(server)):
        pass

    assert (caught.value.failure, caught.value.scope) == (McpFailure.INSUFFICIENT_SCOPE, "tickets:write")


def test_a_scope_refused_in_the_middle_of_a_run_fails_the_call_and_is_remembered(server) -> None:
    with connector(server).open(target(server)) as session:
        server.forbid_scope = "tickets:write"
        outcome = session.call("create_ticket", {"title": "x"})

        assert outcome.error_code == "tool_error"
        assert session.missing_scope == "tickets:write"


def test_too_many_tools_fail_the_listing(server) -> None:
    with connector(server).open(target(server, max_tools=1)) as session, pytest.raises(McpConnectionError) as caught:
        session.list_tools()

    assert caught.value.failure is McpFailure.TOO_MANY_TOOLS


def test_an_oversized_response_is_cut_off(server) -> None:
    server.result = types.CallToolResult(content=[types.TextContent(type="text", text="x" * 200_000)])

    with connector(server, max_bytes=50_000).open(target(server)) as session:
        outcome = session.call("create_ticket", {"title": "x"})

    assert outcome.error_code == "tool_error"
    assert len(outcome.text) < 500


def test_an_internal_address_is_blocked() -> None:
    blocked = SdkMcpConnector(GuardedOutboundHttp(OutboundPolicy()))

    with (
        pytest.raises(McpConnectionError) as caught,
        blocked.open(McpTarget("https://169.254.169.254/mcp", {}, 5, 100)),
    ):
        pass

    assert caught.value.failure is McpFailure.BLOCKED_ADDRESS


def test_an_error_in_the_callers_block_is_not_mistaken_for_a_connection_failure(server) -> None:
    with pytest.raises(ZeroDivisionError), connector(server).open(target(server)):
        _ = 1 / 0
