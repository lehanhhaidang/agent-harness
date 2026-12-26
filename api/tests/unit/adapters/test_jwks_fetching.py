"""Fetching a deployment's key set (JWKS) from the address a workspace admin typed (spec P6-12)."""

import json
import socket
import threading
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial

import pytest

from adapters.auth import host_tokens
from adapters.auth.host_tokens import CompositeHostTokenVerifier
from enums.deployments import TokenFailureReason
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from tests.fakes.host_identity import HostIdentity, reachable, running_host

LIMIT = 0.5
"""Stands for the real time limit, to keep the tests short."""
SLACK = 0.5
DRIPS = 12
DRIP_SECONDS = 0.25


@dataclass
class Site:
    url: str
    requests: list[str] = field(default_factory=list)


Send = Callable[[socket.socket], None]


def reply(body: bytes, status: str = "200 OK", headers: str = "") -> Send:
    head = f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n{headers}\r\n"
    return lambda connection: connection.sendall(head.encode() + body)


def dripping(start: bytes) -> Send:
    """Sends `start`, then a byte at a time, each well within any limit on a single read."""

    def send(connection: socket.socket) -> None:
        connection.sendall(start)
        for _ in range(DRIPS):
            time.sleep(DRIP_SECONDS)
            connection.sendall(b" ")

    return send


@contextmanager
def site(send: Send) -> Generator[Site]:
    listener = socket.create_server(("127.0.0.1", 0), backlog=64)
    found = Site(f"http://127.0.0.1:{listener.getsockname()[1]}/keys")

    def answer(connection: socket.socket) -> None:
        with connection:
            try:
                found.requests.append(connection.recv(4096).split(b"\r\n")[0].decode())
                send(connection)
            except OSError:
                return  # cut off by the client, as the tests want

    def serve() -> None:
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=answer, args=(connection,), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield found
    finally:
        listener.close()


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


@pytest.fixture
def short_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host_tokens, "JWKS_FETCH_SECONDS", LIMIT)


def reason(verifier: CompositeHostTokenVerifier, token: str, url: str) -> TokenFailureReason | None:
    result = verifier.check_signature(token, signing_keys={}, jwks_url=url)
    return result.reason if result.kind == "failed" else None


def all_at_once(calls: list[Callable[[], object]]) -> list[float]:
    """Runs the calls together and returns how long each took."""
    took: list[float] = []

    def timed(call: Callable[[], object]) -> None:
        started = time.monotonic()
        call()
        took.append(time.monotonic() - started)

    threads = [threading.Thread(target=timed, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return took


# ---------- addresses ----------


def test_an_internal_address_gets_no_request_and_looks_like_nothing_is_there(host: HostIdentity) -> None:
    token = host.sign({"sub": "u"})
    verifier = CompositeHostTokenVerifier(GuardedOutboundHttp(OutboundPolicy()))

    with site(reply(b'{"internal": true}')) as internal:
        assert reason(verifier, token, internal.url) is TokenFailureReason.JWKS_BLOCKED
        assert internal.requests == []
    assert reason(verifier, token, "http://127.0.0.1:1/keys") is TokenFailureReason.JWKS_BLOCKED
    assert reason(verifier, token, "https://169.254.169.254/latest") is TokenFailureReason.JWKS_BLOCKED


def test_a_name_that_points_inside_is_refused(host: HostIdentity) -> None:
    def resolver(name: str, port: int = 0, *_args: object, **_kwargs: object) -> list[tuple]:
        del name
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.7", port))]

    verifier = CompositeHostTokenVerifier(GuardedOutboundHttp(OutboundPolicy(), resolver))

    assert reason(verifier, host.sign({"sub": "u"}), "https://keys.example/jwks") is TokenFailureReason.JWKS_BLOCKED


def test_plain_http_is_refused_outside_allowed_networks(host: HostIdentity) -> None:
    def resolver(name: str, port: int = 0, *_args: object, **_kwargs: object) -> list[tuple]:
        del name
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", port))]

    verifier = CompositeHostTokenVerifier(GuardedOutboundHttp(OutboundPolicy(), resolver))

    assert reason(verifier, host.sign({"sub": "u"}), "http://keys.example/jwks") is TokenFailureReason.JWKS_BLOCKED


def test_an_allowed_network_works_and_the_keys_are_kept(host: HostIdentity) -> None:
    jwks = {"keys": [host.public_jwk()]}
    token = host.sign({"sub": "u"})

    with site(reply(json.dumps(jwks).encode())) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url))
        assert [reason(verifier, token, keys.url) for _ in range(3)] == [None] * 3
        assert len(keys.requests) == 1


# ---------- answers ----------


@pytest.mark.parametrize(
    ("send", "expected"),
    [
        (reply(b"", "302 Found", "Location: /elsewhere\r\n"), TokenFailureReason.JWKS_UNREACHABLE),
        (reply(b"{}", "500 Internal Server Error"), TokenFailureReason.JWKS_UNREACHABLE),
        (reply(b'{"keys":[],"x":"' + b"a" * 300_000 + b'"}'), TokenFailureReason.JWKS_UNREACHABLE),
        (reply(b"<h1>hello</h1>"), TokenFailureReason.UNKNOWN_KID),
        (reply(b"[" * 100_000), TokenFailureReason.UNKNOWN_KID),
        (reply(b'{"keys":[]}'), TokenFailureReason.UNKNOWN_KID),
    ],
    ids=["redirect", "error status", "too large", "not json", "deeply nested", "no keys"],
)
def test_answers_that_are_no_key_set(host: HostIdentity, send: Send, expected: TokenFailureReason) -> None:
    with site(send) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url))
        assert reason(verifier, host.sign({"sub": "u"}), keys.url) is expected
        assert keys.requests == ["GET /keys HTTP/1.1"]


@pytest.mark.usefixtures("short_limit")
@pytest.mark.parametrize(
    "start",
    [b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n{", b"HTTP/1.1 200 OK\r\nX-Slow: "],
    ids=["body", "headers"],
)
def test_the_limit_covers_the_whole_answer(host: HostIdentity, start: bytes) -> None:
    with site(dripping(start)) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url))
        started = time.monotonic()
        assert reason(verifier, host.sign({"sub": "u"}), keys.url) is TokenFailureReason.JWKS_UNREACHABLE
        assert time.monotonic() - started < LIMIT + SLACK


# ---------- after a failure, and many at once ----------


def test_an_address_that_failed_rests_and_keeps_its_reason(host: HostIdentity) -> None:
    now = [1000.0]
    token = host.sign({"sub": "u"})

    with site(reply(b"", "503 Service Unavailable")) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url), monotonic=lambda: now[0])
        assert [reason(verifier, token, keys.url) for _ in range(3)] == [TokenFailureReason.JWKS_UNREACHABLE] * 3
        assert len(keys.requests) == 1

        now[0] += host_tokens.JWKS_FAILURE_BACKOFF_SECONDS + 1
        assert reason(verifier, token, keys.url) is TokenFailureReason.JWKS_UNREACHABLE
        assert len(keys.requests) == 2

    blocked = CompositeHostTokenVerifier(GuardedOutboundHttp(OutboundPolicy()))
    assert [reason(blocked, token, "http://10.0.0.1/k") for _ in range(2)] == [TokenFailureReason.JWKS_BLOCKED] * 2


@pytest.mark.parametrize("body", [b"<h1>hello</h1>", b"[]", b'{"keys":[]}'], ids=["not json", "a list", "no keys"])
def test_an_address_without_a_key_set_rests_too(host: HostIdentity, body: bytes) -> None:
    token = host.sign({"sub": "u"})

    with site(reply(body)) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url))
        assert [reason(verifier, token, keys.url) for _ in range(3)] == [TokenFailureReason.UNKNOWN_KID] * 3
        assert len(keys.requests) == 1


@pytest.mark.usefixtures("short_limit")
def test_sign_ins_waiting_for_one_slow_address_give_up_together(host: HostIdentity) -> None:
    token = host.sign({"sub": "u"})

    with site(dripping(b"HTTP/1.1 200 OK\r\nX-Slow: ")) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url))
        took = all_at_once([lambda: reason(verifier, token, keys.url)] * 20)

        assert len(keys.requests) == 1
        assert max(took) < LIMIT + SLACK


@pytest.mark.usefixtures("short_limit")
def test_slow_addresses_take_a_limited_number_of_threads(host: HostIdentity) -> None:
    token = host.sign({"sub": "u"})

    with site(dripping(b"HTTP/1.1 200 OK\r\nX-Slow: ")) as keys:
        verifier = CompositeHostTokenVerifier(reachable(keys.url))
        calls: list[Callable[[], object]] = [partial(reason, verifier, token, f"{keys.url}/{n}") for n in range(30)]
        took = all_at_once(calls)

        assert len(keys.requests) == host_tokens.JWKS_MAX_WAITING
        assert max(took) < LIMIT + SLACK


def test_many_sign_ins_on_a_good_address_all_pass(host: HostIdentity) -> None:
    token = host.sign({"sub": "u"})
    verifier = CompositeHostTokenVerifier(reachable(host.jwks_url))
    reasons: list[TokenFailureReason | None] = []

    all_at_once([lambda: reasons.append(reason(verifier, token, host.jwks_url))] * 40)

    assert reasons == [None] * 40
