"""A saved credential on outgoing requests: where it goes, where it never goes, and that answers do not repeat it."""

import base64
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from adapters.workflows.resource_http import GuardedResourceHttp
from enums.http_credentials import HttpCredentialKind
from services.http_credentials.contracts import HttpAuth
from services.workflows.resources import WebResponse
from services.workflows.run_contracts import NodeFailedError

SECRET = "s3cret+/ with space"
PAIR = base64.b64encode(f"ann:{SECRET}".encode()).decode()


class Network:
    """Clients answering from `service`; `trusted` stands for a network the operator allowed."""

    def __init__(self, service: Callable[[httpx.Request], httpx.Response], trusted: bool = False) -> None:
        self.service, self.trusted = service, trusted
        self.seen: list[httpx.Request] = []

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return self.service(request)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._answer))

    def async_client(self) -> httpx.AsyncClient:
        raise NotImplementedError

    def check_url(self, url: str) -> None:
        del url

    def in_allowed_network(self, url: str) -> bool:
        del url
        return self.trusted


def auth(kind: HttpCredentialKind = HttpCredentialKind.BEARER, **values: str) -> HttpAuth:
    return HttpAuth(kind, ("api.shop.vn", "*.shop.com"), values or {"token": SECRET})


def send(network: Network, url: str, used: HttpAuth | None, headers: dict[str, str] | None = None) -> WebResponse:
    return GuardedResourceHttp(network, network, 10_000).request("GET", url, headers or {}, None, used)


def ok(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"ok": True})


@pytest.mark.parametrize(
    ("used", "header", "value"),
    [
        (auth(), "authorization", f"Bearer {SECRET}"),
        (auth(HttpCredentialKind.BASIC, username="ann", password=SECRET), "authorization", f"Basic {PAIR}"),
        (auth(HttpCredentialKind.HEADER, name="User-Agent", value=SECRET), "user-agent", SECRET),
    ],
)
def test_the_credential_replaces_a_header_of_the_same_name(used: HttpAuth, header: str, value: str) -> None:
    network = Network(ok)
    send(network, "https://api.shop.vn/orders", used, {"user-agent": "mine"})
    assert network.seen[0].headers.get_list(header) == [value]


def test_a_query_credential_replaces_a_parameter_of_the_same_name() -> None:
    network = Network(ok)
    used = auth(HttpCredentialKind.QUERY, name="key", value=SECRET)
    send(network, "https://a.shop.com/orders?page=2&key=***", used)
    assert network.seen[0].url.params.multi_items() == [("page", "2"), ("key", SECRET)]


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("https://evil.example/orders", "credential_host_not_allowed"),
        ("https://shop.com/orders", "credential_host_not_allowed"),
        ("https://api.shop.vn.evil.example/", "credential_host_not_allowed"),
        ("https://api.shop.vn@evil.example/", "invalid_url"),
        ("http://api.shop.vn/orders", "credential_needs_https"),
    ],
)
def test_nothing_is_sent_where_the_credential_may_not_go(url: str, code: str) -> None:
    network = Network(ok)
    with pytest.raises(NodeFailedError) as failed:
        send(network, url, auth())
    assert (failed.value.code, failed.value.retryable, network.seen) == (code, False, [])
    assert SECRET not in failed.value.message


def test_plain_http_is_allowed_in_a_trusted_network_and_without_a_credential() -> None:
    trusted, open_network = Network(ok, trusted=True), Network(ok)
    send(trusted, "http://api.shop.vn/orders", auth())
    send(open_network, "http://anywhere.example/", None)
    assert len(trusted.seen) == len(open_network.seen) == 1
    assert "authorization" not in open_network.seen[0].headers


@pytest.mark.parametrize("target", ["https://evil.example/", "https://api.shop.vn/elsewhere"])
def test_a_redirect_is_never_followed(target: str) -> None:
    network = Network(lambda _request: httpx.Response(302, headers={"location": target}))
    with pytest.raises(NodeFailedError) as failed:
        send(network, "https://api.shop.vn/orders", auth())
    assert failed.value.message == "HTTP 302"
    assert [str(r.url) for r in network.seen] == ["https://api.shop.vn/orders"]


@pytest.mark.parametrize(
    "used",
    [
        auth(),
        auth(HttpCredentialKind.QUERY, name="key", value=SECRET),
        auth(HttpCredentialKind.BASIC, username="ann", password=SECRET),
    ],
)
def test_an_answer_that_repeats_the_request_does_not_show_the_secret(used: HttpAuth) -> None:
    def echo(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = {"next": str(request.url), "headers": dict(request.headers), "plain": SECRET}
        return httpx.Response(200, json=body, headers={"x-echo": SECRET})

    answer = send(Network(echo), "https://api.shop.vn/orders", used)

    shown = answer.data.decode() + str(answer.headers)
    assert json.loads(answer.data)["plain"] == "***"
    for form in (SECRET, PAIR, "s3cret%2B"):
        assert form not in shown
