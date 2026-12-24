"""Connections to a real local server of events (spec W11-07)."""

import asyncio
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from adapters.workflows.event_source import HttpEventSource
from adapters.workflows.resource_http import GuardedResourceHttp
from enums.http_credentials import HttpCredentialKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.http_credentials.contracts import HttpAuth
from services.workflows.listeners import StreamFailedError


class Handler(BaseHTTPRequestHandler):
    seen: list[dict[str, str]] = []

    def do_GET(self) -> None:
        self.seen.append({name.lower(): value for name, value in self.headers.items()})
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/events")
            self.end_headers()
            return
        status = int(self.path[1:]) if self.path[1:].isdigit() else 200
        self.send_response(status)
        self.send_header("Content-Type", "text/html" if self.path == "/page" else "text/event-stream; charset=utf-8")
        self.end_headers()
        if self.path == "/large":
            self.wfile.write(b"data: " + b"x" * 5000)
        else:
            self.wfile.write(b"id: 5\ndata: key-123456 one\n\n")

    def log_message(self, format: str, *args: Any) -> None:
        del format, args


@pytest.fixture
def server() -> Iterator[ThreadingHTTPServer]:
    Handler.seen = []
    found = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=found.serve_forever, daemon=True)
    thread.start()
    yield found
    found.shutdown()
    found.server_close()


def read(server: ThreadingHTTPServer, path: str, auth: HttpAuth | None = None, networks: Any = ("127.0.0.0/8",)) -> Any:
    port = server.server_port
    outbound = GuardedOutboundHttp(OutboundPolicy(allowed_ports=frozenset({port}), allowed_networks=networks))
    source = HttpEventSource(GuardedResourceHttp(outbound, outbound, 1000), 1000)

    async def main() -> Any:
        async with source.connect(f"http://127.0.0.1:{port}{path}", auth, "4") as connection:
            return [event.data async for event in connection.events()], connection.last_id

    return asyncio.run(main())


@pytest.mark.parametrize("path", ["/events", "/moved"])
def test_events(server: ThreadingHTTPServer, path: str) -> None:
    assert read(server, path) == (["key-123456 one"], "5")
    assert (Handler.seen[0]["last-event-id"], Handler.seen[0]["accept"]) == ("4", "text/event-stream")


def test_a_credential_is_sent_and_hidden_and_follows_no_redirect(server: ThreadingHTTPServer) -> None:
    auth = HttpAuth(HttpCredentialKind.HEADER, ("127.0.0.1",), {"name": "X-Key", "value": "key-123456"})
    assert read(server, "/events", auth) == (["*** one"], "5")
    assert Handler.seen[0]["x-key"] == "key-123456"
    with pytest.raises(StreamFailedError, match="HTTP 302"):
        read(server, "/moved", auth)
    with pytest.raises(StreamFailedError) as failed:
        read(server, "/events", HttpAuth(auth.kind, ("a.vn",), auth.values))
    assert (failed.value.code, failed.value.lasting) == ("credential_host_not_allowed", True)


@pytest.mark.parametrize(
    ("path", "code", "lasting"),
    [
        ("/404", "stream_refused", True),
        ("/503", "stream_refused", False),
        ("/204", "stream_refused", True),
        ("/page", "not_an_event_stream", True),
        ("/large", "event_too_large", False),
    ],
)
def test_failures(server: ThreadingHTTPServer, path: str, code: str, lasting: bool) -> None:
    with pytest.raises(StreamFailedError) as failed:
        read(server, path)
    assert (failed.value.code, failed.value.lasting) == (code, lasting)


def test_an_internal_address_is_refused(server: ThreadingHTTPServer) -> None:
    with pytest.raises(StreamFailedError) as failed:
        read(server, "/events", networks=())
    assert (failed.value.code, failed.value.lasting, Handler.seen) == ("address_not_allowed", True, [])
