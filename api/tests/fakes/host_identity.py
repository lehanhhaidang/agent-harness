"""A fake host site: an ES256 key pair, a JWKS served on localhost, and a token signer."""

import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy

KEY_ID = "host-key-1"
ISSUER = "https://host.example.com"
AUDIENCE = "agent-harness"


@dataclass
class HostIdentity:
    private_key: ec.EllipticCurvePrivateKey
    jwks_url: str

    def public_jwk(self) -> dict[str, Any]:
        return json.loads(_jwks(self.private_key))["keys"][0]

    def sign(self, claims: dict[str, Any], *, kid: str = KEY_ID, expires_in: int = 300) -> str:
        now = datetime.now(UTC)
        payload = {"iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + timedelta(seconds=expires_in), **claims}
        return jwt.encode(payload, self.private_key, algorithm="ES256", headers={"kid": kid})


def _jwks(private_key: ec.EllipticCurvePrivateKey) -> bytes:
    jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    jwk |= {"kid": KEY_ID, "use": "sig", "alg": "ES256"}
    return json.dumps({"keys": [jwk]}).encode()


@contextmanager
def running_host() -> Generator[HostIdentity]:
    """Serve the JWKS at `http://127.0.0.1:<port>/jwks.json` for the duration of the block."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    body = _jwks(private_key)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield HostIdentity(private_key=private_key, jwks_url=f"http://127.0.0.1:{server.server_port}/jwks.json")
    finally:
        server.shutdown()
        server.server_close()


def reachable(url: str) -> GuardedOutboundHttp:
    """The real guarded client, allowed to reach the port of this loopback server only."""
    port = urlsplit(url).port or 80
    return GuardedOutboundHttp(OutboundPolicy(allowed_ports=frozenset({port}), allowed_networks=("127.0.0.0/8",)))


def let_app_reach(client: TestClient, host: HostIdentity) -> None:
    """The app refuses private addresses, and the fake host is on one. Allows it for host sign-in only."""
    client.app.state.services.widget.host_tokens.outbound = reachable(host.jwks_url)  # pyrefly: ignore[missing-attribute]
