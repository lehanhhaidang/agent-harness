"""Web tools (spec P3-02, item 7): page text, allowed hosts, internal addresses, and download caps."""

import json

import httpx
import pytest

from enums.tools import ToolErrorCode
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from providers.tool.web import WebToolPlugin, host_allowed
from tests.fakes.tools import MockOutbound, invocation

ARTICLE = (
    "<html><head><title>Refund policy</title></head><body><nav>Home | Shop</nav><article><h1>Refund policy</h1>"
    + "<p>Refunds are paid within five days of the return arriving at our warehouse.</p>" * 8
    + "</article><footer>Copyright</footer></body></html>"
)


def page(body: str | bytes, content_type: str = "text/html; charset=utf-8", status: int = 200) -> MockOutbound:
    content = body.encode() if isinstance(body, str) else body
    return MockOutbound(lambda _: httpx.Response(status, content=content, headers={"content-type": content_type}))


def test_fetch_page_returns_the_title_and_main_text() -> None:
    outcome = WebToolPlugin(page(ARTICLE)).invoke(invocation("fetch_page", {"url": "https://shop.example.com/refunds"}))

    assert outcome.error_code is None
    assert outcome.text.startswith("Title: Refund policy")
    assert "Refunds are paid within five days" in outcome.text
    assert "Home | Shop" not in outcome.text


def test_fetch_page_returns_plain_text_and_json_as_they_are() -> None:
    text = WebToolPlugin(page("just text", "text/plain")).invoke(invocation("fetch_page", {"url": "https://a.example"}))
    data = WebToolPlugin(page('{"a": 1}', "application/json")).invoke(
        invocation("fetch_page", {"url": "https://a.example"})
    )

    assert (text.text, data.text) == ("just text", '{"a": 1}')


def test_fetch_page_refuses_other_content() -> None:
    outcome = WebToolPlugin(page(b"%PDF-1.7", "application/pdf")).invoke(
        invocation("fetch_page", {"url": "https://a.example/f.pdf"})
    )

    assert outcome.error_code == ToolErrorCode.UNSUPPORTED_CONTENT


def test_fetch_page_reports_an_error_status() -> None:
    outcome = WebToolPlugin(page("gone", "text/plain", 404)).invoke(
        invocation("fetch_page", {"url": "https://a.example"})
    )

    assert outcome.error_code == ToolErrorCode.UPSTREAM_INVALID_REQUEST


def test_downloads_are_cut_at_the_byte_cap() -> None:
    outcome = WebToolPlugin(page("x" * 5_000, "text/plain"), max_bytes=1_000).invoke(
        invocation("fetch_page", {"url": "https://a.example"})
    )

    assert outcome.text.startswith("x" * 1_000)
    assert "x" * 1_001 not in outcome.text
    assert "download limit" in outcome.text


@pytest.mark.parametrize(
    ("tool", "arguments", "settings"),
    [
        ("fetch_page", {"url": "http://127.0.0.1/admin"}, {}),
        ("fetch_page", {"url": "http://169.254.169.254/latest/meta-data"}, {}),
        ("http_request", {"url": "http://10.0.0.5/internal"}, {"allowed_hosts": "10.0.0.5"}),
    ],
)
def test_internal_addresses_are_blocked_even_when_allowed_by_host(tool, arguments, settings) -> None:
    plugin = WebToolPlugin(GuardedOutboundHttp(OutboundPolicy()))

    outcome = plugin.invoke(invocation(tool, arguments, settings=settings))

    assert outcome.error_code == ToolErrorCode.BLOCKED_ADDRESS


def test_a_url_that_is_not_http_is_an_invalid_argument() -> None:
    outcome = WebToolPlugin(page("x")).invoke(invocation("fetch_page", {"url": "ftp://files.example.com/a"}))

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS


def test_http_request_calls_an_allowed_host_with_fixed_headers_and_returns_the_status() -> None:
    outbound = MockOutbound(lambda _: httpx.Response(201, json={"id": 7}))
    settings = {"allowed_hosts": "api.example.com", "headers": "Authorization: Bearer secret-token"}

    outcome = WebToolPlugin(outbound).invoke(
        invocation(
            "http_request",
            {"method": "POST", "url": "https://api.example.com/orders", "query": {"v": "2"}, "body": {"sku": "A1"}},
            settings=settings,
        )
    )

    [sent] = outbound.requests
    assert sent.headers["authorization"] == "Bearer secret-token"
    assert json.loads(sent.content) == {"sku": "A1"}
    assert sent.url.params["v"] == "2"
    assert outcome.text.startswith("Status: 201")
    assert "secret-token" not in outcome.text


def test_http_request_returns_error_statuses_for_the_model_to_read() -> None:
    outbound = MockOutbound(lambda _: httpx.Response(500, text="database down"))

    outcome = WebToolPlugin(outbound).invoke(
        invocation("http_request", {"url": "https://api.example.com/x"}, settings={"allowed_hosts": "api.example.com"})
    )

    assert outcome.error_code is None
    assert outcome.text == "Status: 500\n\ndatabase down"


@pytest.mark.parametrize("allowed", ["", "other.example.com", "*.example.com"])
def test_http_request_refuses_hosts_outside_the_list(allowed) -> None:
    outbound = MockOutbound(lambda _: httpx.Response(200))

    outcome = WebToolPlugin(outbound).invoke(
        invocation("http_request", {"url": "https://example.com/x"}, settings={"allowed_hosts": allowed})
    )

    assert outcome.error_code == ToolErrorCode.HOST_NOT_ALLOWED
    assert outbound.requests == []


def test_http_request_refuses_a_redirect_to_another_host() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.example.com":
            return httpx.Response(302, headers={"location": "https://evil.example.net/steal"})
        return httpx.Response(200, text="stolen")

    outbound = MockOutbound(answer)

    outcome = WebToolPlugin(outbound).invoke(
        invocation("http_request", {"url": "https://api.example.com/x"}, settings={"allowed_hosts": "api.example.com"})
    )

    assert outcome.error_code == ToolErrorCode.HOST_NOT_ALLOWED
    assert [r.url.host for r in outbound.requests] == ["api.example.com"]


def test_http_request_refuses_other_methods() -> None:
    outcome = WebToolPlugin(page("x")).invoke(
        invocation(
            "http_request", {"method": "DELETE", "url": "https://a.example"}, settings={"allowed_hosts": "a.example"}
        )
    )

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS


@pytest.mark.parametrize(
    ("host", "allowed", "expected"),
    [
        ("api.example.com", ("api.example.com",), True),
        ("API.Example.com.", ("api.example.com",), True),
        ("eu.api.example.com", ("*.example.com",), True),
        ("example.com", ("*.example.com",), False),
        ("badexample.com", ("*.example.com",), False),
        ("api.example.com", (), False),
    ],
)
def test_host_matching(host, allowed, expected) -> None:
    assert host_allowed(host, allowed) is expected
