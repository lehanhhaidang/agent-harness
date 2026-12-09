"""Acceptance tests for the guarded outbound client.

These gate the ssrfguard dependency: rerun them on every upgrade. Servers run on
127.0.0.1, which the tests allow explicitly; a stub resolver stands in for DNS, so
nothing leaves the machine.
"""

import asyncio
import datetime
import socket
import ssl
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy, OutboundRefusedError, blocked_by_policy

LOOPBACK = ("127.0.0.0/8",)


class _Handler(BaseHTTPRequestHandler):
    """`/redirect?to=<url>` answers 302 to that URL; anything else answers 200 with the Host header."""

    def do_GET(self) -> None:
        if self.path.startswith("/redirect?to="):
            self.send_response(302)
            self.send_header("Location", self.path.removeprefix("/redirect?to="))
            self.end_headers()
            return
        body = (self.headers.get("Host") or "").encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        del format, args


@pytest.fixture
def server() -> Iterator[ThreadingHTTPServer]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def port_of(httpd: ThreadingHTTPServer) -> int:
    return httpd.server_address[1]


class ScriptedResolver:
    """Answers each lookup of a name with the next address in its script, and counts lookups."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = answers
        self.calls = 0

    def __call__(self, host: str, port: int = 0, *args: object, **kwargs: object) -> list[tuple]:
        del host, args, kwargs
        address = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port))]


def loopback_http(port: int, resolver: ScriptedResolver | None = None) -> GuardedOutboundHttp:
    policy = OutboundPolicy(allowed_networks=LOOPBACK, allowed_ports=frozenset({80, 443, port}))
    return GuardedOutboundHttp(policy, resolver)


# ---------- addresses ----------


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.1.2.3/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.100.100.200/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/",
        "http://[fd00::1]/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://127.1/",
        "http://user@example.com/",
        "file:///etc/passwd",
        "http://example.com:5432/",
    ],
)
def test_internal_and_disguised_targets_are_refused_before_any_request(url: str) -> None:
    """httpx itself rejects some encodings (`0177.0.0.1`) before the guard sees them; both are refusals."""
    with (
        GuardedOutboundHttp(OutboundPolicy()).client() as client,
        pytest.raises((OutboundRefusedError, httpx.InvalidURL)),
    ):
        client.get(url)


def test_a_name_that_resolves_to_a_private_address_is_refused() -> None:
    resolver = ScriptedResolver(["10.0.0.7"])

    with GuardedOutboundHttp(OutboundPolicy(), resolver).client() as client, pytest.raises(OutboundRefusedError):
        client.get("http://innocent.example/")


def test_a_name_with_one_private_answer_among_public_ones_is_refused() -> None:
    def mixed(host: str, port: int = 0, *args: object, **kwargs: object) -> list[tuple]:
        del host, args, kwargs
        return [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.215.14", port)),
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port)),
        ]

    with GuardedOutboundHttp(OutboundPolicy(), mixed).client() as client, pytest.raises(OutboundRefusedError):
        client.get("http://rebind.example/")


# ---------- DNS rebinding ----------


def test_the_connection_goes_to_the_address_that_was_checked(server: ThreadingHTTPServer) -> None:
    """First answer allowed, every later answer denied: the request must still reach the first one."""
    resolver = ScriptedResolver(["127.0.0.1", "169.254.169.254"])

    with loopback_http(port_of(server), resolver).client() as client:
        response = client.get(f"http://rebind.example:{port_of(server)}/")

    assert response.status_code == 200
    assert resolver.calls == 1


def test_a_denied_first_answer_is_refused_even_if_a_later_one_would_be_allowed(server: ThreadingHTTPServer) -> None:
    resolver = ScriptedResolver(["169.254.169.254", "127.0.0.1"])

    with loopback_http(port_of(server), resolver).client() as client, pytest.raises(OutboundRefusedError):
        client.get(f"http://rebind.example:{port_of(server)}/")


def test_the_host_header_keeps_the_name(server: ThreadingHTTPServer) -> None:
    resolver = ScriptedResolver(["127.0.0.1"])

    with loopback_http(port_of(server), resolver).client() as client:
        response = client.get(f"http://named.example:{port_of(server)}/")

    assert response.text == f"named.example:{port_of(server)}"


# ---------- redirects ----------


def test_a_redirect_to_an_internal_address_is_refused(server: ThreadingHTTPServer) -> None:
    url = f"http://127.0.0.1:{port_of(server)}/redirect?to=http://169.254.169.254/latest/meta-data/"

    with loopback_http(port_of(server)).client() as client, pytest.raises(OutboundRefusedError):
        client.get(url, follow_redirects=True)


def test_redirect_chains_are_capped(server: ThreadingHTTPServer) -> None:
    base = f"http://127.0.0.1:{port_of(server)}"
    url = f"{base}/redirect?to={base}/redirect?to={base}/"
    policy = OutboundPolicy(allowed_networks=LOOPBACK, allowed_ports=frozenset({port_of(server)}), max_redirects=1)

    with GuardedOutboundHttp(policy).client() as client, pytest.raises(OutboundRefusedError):
        client.get(url, follow_redirects=True)


# ---------- async ----------


async def _fetch(http: GuardedOutboundHttp, url: str) -> httpx.Response:
    async with http.async_client() as client:
        return await client.get(url)


def test_the_async_client_applies_the_same_policy(server: ThreadingHTTPServer) -> None:

    http = loopback_http(port_of(server))
    assert asyncio.run(_fetch(http, f"http://127.0.0.1:{port_of(server)}/")).status_code == 200
    with pytest.raises(OutboundRefusedError):
        asyncio.run(_fetch(GuardedOutboundHttp(OutboundPolicy()), "http://169.254.169.254/"))


# ---------- TLS ----------


def _certificate(tmp_path: Path, name: str) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return cert_path, key_path


@pytest.fixture
def tls_server(server: ThreadingHTTPServer, tmp_path: Path) -> tuple[ThreadingHTTPServer, ssl.SSLContext]:
    cert_path, key_path = _certificate(tmp_path, "secure.example")
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert_path, key_path)
    server.socket = server_context.wrap_socket(server.socket, server_side=True)
    client_context = ssl.create_default_context(cafile=str(cert_path))
    return server, client_context


def test_tls_is_verified_against_the_name_not_the_pinned_address(
    tls_server: tuple[ThreadingHTTPServer, ssl.SSLContext],
) -> None:
    server, trust = tls_server
    port = port_of(server)
    policy = OutboundPolicy(allowed_networks=LOOPBACK, allowed_ports=frozenset({port}))

    with GuardedOutboundHttp(policy, ScriptedResolver(["127.0.0.1"]), verify=trust).client() as client:
        assert client.get(f"https://secure.example:{port}/").status_code == 200

    with (
        GuardedOutboundHttp(policy, ScriptedResolver(["127.0.0.1"]), verify=trust).client() as client,
        pytest.raises(httpx.ConnectError, match="(?i)certificate|hostname"),
    ):
        client.get(f"https://other.example:{port}/")


# ---------- proxies and configuration ----------


def test_environment_proxies_are_ignored(server: ThreadingHTTPServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://10.9.9.9:3128")
    monkeypatch.setenv("HTTPS_PROXY", "http://10.9.9.9:3128")

    with loopback_http(port_of(server)).client() as client:
        assert client.get(f"http://127.0.0.1:{port_of(server)}/").status_code == 200


def test_an_operator_proxy_is_accepted() -> None:
    http = GuardedOutboundHttp(OutboundPolicy(proxy_url="http://egress-proxy:3128"))

    with http.client() as client:
        assert isinstance(client, httpx.Client)


def test_an_invalid_allowed_network_fails_at_construction() -> None:
    with pytest.raises(ValueError, match="does not appear to be an IPv4 or IPv6 network"):
        GuardedOutboundHttp(OutboundPolicy(allowed_networks=("not-a-network",)))


def test_refusals_are_recognised_through_wrapping_errors() -> None:
    try:
        with GuardedOutboundHttp(OutboundPolicy()).client() as client:
            client.get("http://127.0.0.1/")
    except OutboundRefusedError as refused:
        wrapped = RuntimeError("sdk failure")
        wrapped.__cause__ = refused
        assert blocked_by_policy(wrapped)
    assert not blocked_by_policy(RuntimeError("other"))


# ---------- sockets for other protocols (SMTP) ----------


@pytest.mark.parametrize(("host", "port"), [("127.0.0.1", 587), ("169.254.169.254", 25), ("::1", 465)])
def test_a_socket_to_an_internal_address_is_refused(host: str, port: int) -> None:
    with pytest.raises(OutboundRefusedError):
        GuardedOutboundHttp(OutboundPolicy()).open_socket(host, port, 1.0)


def test_a_socket_to_a_name_that_resolves_privately_is_refused() -> None:
    with pytest.raises(OutboundRefusedError):
        GuardedOutboundHttp(OutboundPolicy(), ScriptedResolver(["10.0.0.7"])).open_socket("mail.example", 587, 1.0)


def test_a_socket_to_a_port_outside_the_mail_ports_is_refused() -> None:
    with pytest.raises(OutboundRefusedError):
        GuardedOutboundHttp(OutboundPolicy()).open_socket("example.com", 22, 1.0)


def test_a_socket_reaches_an_allowed_network_on_an_allowed_port(server: ThreadingHTTPServer) -> None:
    port = port_of(server)
    policy = OutboundPolicy(allowed_networks=("127.0.0.0/8",), allowed_socket_ports=frozenset({port}))

    with GuardedOutboundHttp(policy).open_socket("127.0.0.1", port, 2.0) as connection:
        assert connection.getpeername()[1] == port
