"""The client IP behind trusted proxies (spec P2-05 example 10)."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from starlette.requests import Request

from controllers.widget.client_ip import client_ip


def request(forwarded: str | None, peer: str = "10.0.0.2") -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request({"type": "http", "headers": headers, "client": (peer, 5000)})


def services(hops: int) -> Any:
    return cast(Any, SimpleNamespace(chat_transport=SimpleNamespace(trusted_proxy_hops=hops)))


@pytest.mark.parametrize(
    ("forwarded", "hops", "expected"),
    [
        ("203.0.113.7", 1, "203.0.113.7"),
        ("1.1.1.1, 203.0.113.7", 1, "203.0.113.7"),  # a forged left entry is ignored
        ("203.0.113.7, 172.18.0.5", 2, "203.0.113.7"),
        ("203.0.113.7", 3, "203.0.113.7"),  # fewer entries than hops: the leftmost
        ("203.0.113.7", 0, "10.0.0.2"),  # header ignored
        (None, 1, "10.0.0.2"),  # no header: the connection's address
    ],
)
def test_client_ip(forwarded: str | None, hops: int, expected: str) -> None:
    assert client_ip(request(forwarded), services(hops)) == expected
