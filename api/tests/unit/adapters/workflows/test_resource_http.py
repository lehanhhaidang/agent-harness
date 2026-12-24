"""A saved credential on outgoing requests: where it goes, where it never goes, and that answers do not repeat it."""

import base64
import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any
from urllib.parse import parse_qsl, quote_plus

import httpx
import pytest

from adapters.workflows.client_tokens import ClientTokens
from adapters.workflows.resource_http import GuardedResourceHttp
from enums.http_credentials import HttpCredentialKind
from services.http_credentials.contracts import HttpAuth
from services.workflows.resources import WebResponse
from services.workflows.run_contracts import HttpFailedError, NodeFailedError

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


def test_every_header_of_a_credential_is_sent_and_hidden() -> None:
    def echo(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=dict(request.headers))

    network = Network(echo)
    used = auth(HttpCredentialKind.HEADERS, **{"X-App": "app-0123456789", "X-Key": SECRET})
    answer = send(network, "https://api.shop.vn/orders", used, {"x-app": "mine", "accept": "text/csv"})

    sent = network.seen[0].headers
    assert (sent.get_list("x-app"), sent["x-key"], sent["accept"]) == (["app-0123456789"], SECRET, "text/csv")
    shown = json.loads(answer.data)
    assert (shown["x-app"], shown["x-key"]) == ("***", "***")


# ---------- client credentials ----------


class Shop:
    """A token server and an API that takes only its newest token."""

    def __init__(self, **token: Any) -> None:
        self.token = {"token_type": "Bearer", "expires_in": 3600} | token
        self.given = 0
        self.accepts: str | None = None
        self.token_answer: httpx.Response | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "id.shop.vn":
            if self.token_answer:
                return self.token_answer
            self.given += 1
            return httpx.Response(200, json={"access_token": f"token-number-{self.given}"} | self.token)
        accepted = self.accepts or f"token-number-{self.given}"
        good = request.headers["authorization"] == f"Bearer {accepted}"
        return httpx.Response(200 if good else 401, json={"sent": request.headers["authorization"]})


class MemoryTokens:
    def __init__(self) -> None:
        self.kept: dict[str, tuple[str, int]] = {}

    def get(self, key: str) -> str | None:
        return self.kept.get(key, (None, 0))[0]

    def put(self, key: str, token: str, seconds: int) -> None:
        self.kept[key] = (token, seconds)


def app(**values: str) -> HttpAuth:
    known = {"token_url": "https://id.shop.vn/token", "client_id": "my app", "client_secret": SECRET}
    return HttpAuth(HttpCredentialKind.OAUTH2_CLIENT, ("api.shop.vn",), known | values, key="k1")


def call(network: Network, used: HttpAuth, tokens: MemoryTokens, method: str = "GET") -> WebResponse:
    http = GuardedResourceHttp(network, network, 10_000, ClientTokens(network, network, tokens))
    return http.request(method, "https://api.shop.vn/orders", {}, None, used)


def test_a_token_is_asked_for_once_and_kept_until_just_before_it_ends() -> None:
    network, tokens = Network(Shop()), MemoryTokens()

    first, _ = call(network, app(scope="read"), tokens), call(network, app(scope="read"), tokens)

    asked = [r for r in network.seen if r.url.host == "id.shop.vn"]
    assert len(asked) == 1
    pair = base64.b64encode(f"my+app:{quote_plus(SECRET)}".encode()).decode()
    assert asked[0].headers["authorization"] == f"Basic {pair}"
    assert dict(parse_qsl(asked[0].content.decode())) == {"grant_type": "client_credentials", "scope": "read"}
    assert tokens.kept == {"k1": ("token-number-1", 3540)}
    assert json.loads(first.data) == {"sent": "Bearer ***"}


def test_the_client_may_be_named_in_the_body() -> None:
    network = Network(Shop())
    call(network, app(client_auth="body"), MemoryTokens())
    asked = network.seen[0]
    assert "authorization" not in asked.headers
    form = {"grant_type": "client_credentials", "client_id": "my app", "client_secret": SECRET}
    assert dict(parse_qsl(asked.content.decode())) == form


@pytest.mark.parametrize(("ends", "kept"), [(None, 300), ("120", 60), (30, None), ("soon", 300)])
def test_how_long_a_token_is_kept(ends: Any, kept: int | None) -> None:
    tokens = MemoryTokens()
    call(Network(Shop(expires_in=ends)), app(), tokens)
    assert [seconds for _, seconds in tokens.kept.values()] == ([kept] if kept else [])


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_refused_token_is_replaced_once(method: str) -> None:
    network, tokens = Network(Shop()), MemoryTokens()
    tokens.put("k1", "token-of-yesterday", 100)

    call(network, app(), tokens, method)

    assert [r.url.host for r in network.seen] == ["api.shop.vn", "id.shop.vn", "api.shop.vn"]
    assert tokens.get("k1") == "token-number-1"


def test_a_second_refusal_fails() -> None:
    shop = Shop()
    shop.accepts = "nothing"
    network = Network(shop)
    with pytest.raises(NodeFailedError) as failed:
        call(network, app(), MemoryTokens())
    assert (failed.value.message, shop.given) == ("HTTP 401", 2)


@pytest.mark.parametrize(
    ("answer", "says", "again"),
    [
        (httpx.Response(401, json={"error": "invalid_client", "error_description": SECRET}), "invalid_client", False),
        (httpx.Response(400, json={"error": f"<b>{SECRET}"}), "HTTP 400", False),
        (httpx.Response(503, text=SECRET), "HTTP 503", True),
        (httpx.Response(302, headers={"location": "https://evil.example"}), "HTTP 302", False),
        (httpx.Response(200, text="hello"), "no token", False),
        (httpx.Response(200, json={"access_token": "a\r\nb"}), "no token", False),
    ],
)
def test_a_failed_token_request_never_reaches_the_api(answer: httpx.Response, says: str, again: bool) -> None:
    shop = Shop()
    shop.token_answer = answer
    network = Network(shop)
    with pytest.raises(HttpFailedError) as failed:
        call(network, app(), MemoryTokens(), "POST")
    error = failed.value
    assert (error.code, error.retryable, error.may_have_acted) == ("credential_token_failed", again, False)
    assert says in error.message
    assert SECRET not in error.message
    assert len(network.seen) == 1


@pytest.mark.parametrize("url", ["http://id.shop.vn/token", "https://api.shop.vn/x"])
def test_no_secret_leaves_for_an_address_that_is_not_allowed(url: str) -> None:
    """Plain http for the token, or an API host the credential does not name."""
    network = Network(Shop())
    used = app(token_url=url) if url.startswith("http:") else replace(app(), allowed_hosts=("other.vn",))
    with pytest.raises(NodeFailedError):
        call(network, used, MemoryTokens())
    assert network.seen == []
