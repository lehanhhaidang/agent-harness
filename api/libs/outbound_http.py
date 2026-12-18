"""Outbound HTTP that cannot be pointed at internal addresses.

Every request to a URL that an admin, an end user, or a model can influence (provider
base URLs, tools, MCP servers, the External Knowledge API) goes through a client from
`OutboundHttp`. The clients come from ssrfguard: they resolve a name once, check every
answer against the denied address table (private, loopback, link-local, cloud metadata,
and IPv6 forms that embed them), connect to the checked address and verify the peer, so
a DNS answer that changes between the check and the connection cannot redirect them.

Invariant: a client built here never connects to a denied address unless the operator
listed its network in `allowed_networks`, and never follows a proxy unless the operator
set `proxy_url`. Environment proxies (`HTTP_PROXY`, ...) are ignored.

Services the operator runs next to the harness (docling-serve, unstructured-api) are not
reached through these clients: their URLs come from operator settings, not from anyone
who could aim them elsewhere, and they live on private addresses that must stay denied
here.
"""

import socket
import ssl
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from ipaddress import ip_network
from typing import Any, Protocol

import httpx
from ssrfguard import Policy, SSRFGuardError, connect, resolve
from ssrfguard.httpx import AsyncClient as GuardedAsyncClient
from ssrfguard.httpx import Client as GuardedClient

DEFAULT_HTTP_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
"""Default read/connect timeout for outbound tool and OpenAPI HTTP calls."""
HEALTH_CHECK_TIMEOUT_SECONDS = 3.0
"""Short probe timeout for optional local services (Docling, Unstructured)."""

type Resolver = Callable[..., Iterable[tuple[Any, ...]]]
"""A stand-in for `socket.getaddrinfo`; whatever it returns is still checked."""

OutboundRefusedError = SSRFGuardError
"""Raised by a guarded client when the policy refuses a URL, an address, a proxy, or a redirect.

It is not an `httpx` error and not an `OSError`; SDKs may let it through unwrapped, so callers
catch it next to their transport errors."""


@dataclass(frozen=True, slots=True)
class OutboundPolicy:
    """What outbound clients may reach. Set by the operator; workspaces cannot change it."""

    allowed_ports: frozenset[int] = frozenset({80, 443})
    allowed_networks: tuple[str, ...] = ()
    """CIDR ranges allowed although the address table denies them, for example a LAN model server."""
    connect_timeout_seconds: float = 5.0
    read_timeout_seconds: float = 300.0
    """Long by default: model responses stream for minutes."""
    max_redirects: int = 5
    proxy_url: str | None = None
    """Egress proxy for every request. None connects directly, with address pinning."""
    allowed_socket_ports: frozenset[int] = frozenset({25, 465, 587})
    """Ports `open_socket` may reach (mail submission for the email tool); never through the proxy."""


class OutboundHttp(Protocol):
    """Builds guarded HTTP clients. The caller owns each client and must close it."""

    def client(self) -> httpx.Client: ...

    def async_client(self) -> httpx.AsyncClient:
        """Bound to the event loop that first uses it; build one per loop."""
        ...


class OutboundUrlCheck(Protocol):
    """Checks a URL ahead of time, for a URL that is stored to be called later (a tool's server)."""

    def check_url(self, url: str) -> None:
        """Raises `OutboundRefusedError` when the URL, its port, or every address its host resolves to is refused.

        A later request is checked again; this only refuses an address early, when the admin saves it.
        """
        ...


class OutboundNetworkCheck(OutboundUrlCheck, Protocol):
    def in_allowed_network(self, url: str) -> bool:
        """Whether every address of the URL's host is in a network the operator listed in `allowed_networks`.

        For a rule that trusts those networks more, such as plain http. False when the host does not
        resolve. Raises `OutboundRefusedError` like `check_url`.
        """
        ...


class OutboundSockets(Protocol):
    """Guarded TCP connections for protocols other than HTTP. `GuardedOutboundHttp` implements it too."""

    def open_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        """A TCP connection for a protocol other than HTTP (SMTP), checked like an HTTP request.

        The name is resolved once and the connection goes to a checked address. Raises
        `OutboundRefusedError` when the port or every address is refused, `OSError` when the
        connection fails. The caller owns and closes the socket.
        """
        ...


class GuardedOutboundHttp:
    """`OutboundHttp` on ssrfguard.

    Raises `ValueError` at construction when the policy cannot be satisfied (a bad CIDR, a
    port out of range), so a typo in operator settings fails at startup.
    """

    def __init__(
        self, policy: OutboundPolicy, resolver: Resolver | None = None, verify: ssl.SSLContext | bool = True
    ) -> None:
        """`verify` replaces the default trust store, for a private CA; certificates are always checked by name."""
        self._guard = Policy(
            allowed_ports=policy.allowed_ports,
            allowed_networks=tuple(ip_network(cidr) for cidr in policy.allowed_networks),
            max_redirects=policy.max_redirects,
            allow_proxy=policy.proxy_url is not None,
        )
        self._socket_guard = Policy(
            allowed_schemes=frozenset({"tcp"}),
            allowed_ports=policy.allowed_socket_ports,
            allowed_networks=tuple(ip_network(cidr) for cidr in policy.allowed_networks),
        )
        self._resolver = resolver
        self._options: dict[str, Any] = {
            "timeout": httpx.Timeout(policy.read_timeout_seconds, connect=policy.connect_timeout_seconds),
            "trust_env": False,
            "verify": verify,
        }
        if policy.proxy_url is not None:
            self._options["proxy"] = policy.proxy_url

    def client(self) -> httpx.Client:
        return GuardedClient(policy=self._guard, resolver=self._resolver, **self._options)

    def async_client(self) -> httpx.AsyncClient:
        return GuardedAsyncClient(policy=self._guard, resolver=self._resolver, **self._options)

    def check_url(self, url: str) -> None:
        resolve(self._guard.check_url(url), policy=self._guard, resolver=self._resolver)

    def in_allowed_network(self, url: str) -> bool:
        try:
            addresses = resolve(self._guard.check_url(url), policy=self._guard, resolver=self._resolver)
        except OSError:
            return False
        return all(
            any(a.ip.version == n.version and a.ip in n for n in self._guard.allowed_networks) for a in addresses
        )

    def open_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        target = self._socket_guard.check_url(f"tcp://{_authority(host)}:{port}")
        addresses = resolve(target, policy=self._socket_guard, resolver=self._resolver)
        return connect(addresses, policy=self._socket_guard, timeout=timeout)


def _authority(host: str) -> str:
    """An IPv6 literal needs brackets inside a URL."""
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def blocked_by_policy(error: BaseException) -> bool:
    """Whether `error`, or anything it was raised from, is a refusal by the outbound policy.

    SDKs wrap transport failures in their own errors, so the refusal is usually a cause.
    """
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        if isinstance(current, SSRFGuardError):
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False
