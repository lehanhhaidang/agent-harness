"""Address checks and document fetching for custom tools (spec P3-04, items 1, 4, and 8)."""

import socket

import httpx
import pytest

from adapters.openapi.outbound import GuardedAddressChecker, GuardedDocumentFetcher
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.tools.custom_contracts import OpenApiFetchError, OpenApiTooLargeError, ToolUrlBlockedError
from tests.fakes.tools import MockOutbound


def unresolvable(*_args: object, **_kwargs: object) -> list[tuple]:
    raise socket.gaierror("no such host")


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1/api", "http://169.254.169.254", "ftp://files.example.com", "http://[::1]/"]
)
def test_internal_or_non_http_urls_are_blocked(url: str) -> None:
    with pytest.raises(ToolUrlBlockedError):
        GuardedAddressChecker(GuardedOutboundHttp(OutboundPolicy())).check(url)


def test_a_host_that_does_not_resolve_yet_is_accepted() -> None:
    GuardedAddressChecker(GuardedOutboundHttp(OutboundPolicy(), unresolvable)).check("https://new-api.example.com")


def test_fetching_returns_the_text_or_refuses_errors_and_large_documents() -> None:
    good = MockOutbound(lambda _: httpx.Response(200, text="openapi: 3.0.3"))
    missing = MockOutbound(lambda _: httpx.Response(404, text="no"))
    large = MockOutbound(lambda _: httpx.Response(200, text="x" * 100))

    assert GuardedDocumentFetcher(good).fetch("https://docs.example.com/o.yaml", 1_000) == "openapi: 3.0.3"
    with pytest.raises(OpenApiFetchError):
        GuardedDocumentFetcher(missing).fetch("https://docs.example.com/o.yaml", 1_000)
    with pytest.raises(OpenApiTooLargeError):
        GuardedDocumentFetcher(large).fetch("https://docs.example.com/o.yaml", 10)


def test_fetching_an_internal_url_is_blocked() -> None:
    with pytest.raises(ToolUrlBlockedError):
        GuardedDocumentFetcher(GuardedOutboundHttp(OutboundPolicy())).fetch("http://10.0.0.1/openapi.json", 1_000)
