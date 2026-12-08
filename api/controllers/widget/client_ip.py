"""The client's IP address as seen through the trusted proxies in front of the API."""

from typing import Annotated

from fastapi import Depends, Request

from extensions.dependencies import ServicesDep


def client_ip(request: Request, services: ServicesDep) -> str:
    """The `X-Forwarded-For` entry `trusted_proxy_hops` from the right, else the connection's address.

    Each trusted proxy appends the address it received the request from, so the entries further left
    may be forged by the client and are never used.
    """
    peer = request.client.host if request.client else "unknown"
    hops = services.chat_transport.trusted_proxy_hops
    if hops <= 0:
        return peer
    forwarded = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if not forwarded:
        return peer
    return forwarded[-min(hops, len(forwarded))]


ClientIpDep = Annotated[str, Depends(client_ip)]
