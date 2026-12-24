"""Which headers an HTTP Request step may name itself (spec W10-06, item 8)."""

import pytest
from pydantic import ValidationError

from domain.workflows.resource_nodes import Request


@pytest.mark.parametrize(
    "name", ["Accept", "Notion-Version", "X-GitHub-Api-Version", "Idempotency-Key", "If-None-Match"]
)
def test_ordinary_headers_are_allowed(name: str) -> None:
    assert Request(url="https://a.example", headers={name: "1"}).headers == {name: "1"}


@pytest.mark.parametrize(
    "name",
    [
        "Authorization",
        "proxy-authorization",
        "Cookie",
        "Host",
        "Content-Length",
        "Transfer-Encoding",
        "Connection",
        "X-Api-Key",
        "apikey",
        "X-API_KEY",
        "X-Shop-Access-Token",
        "Client-Secret",
        "X-Password",
        "X-Auth-Key",
        "",
        "Bad Name",
        "X-A\r\nCookie",
    ],
)
def test_secrets_and_headers_of_the_connection_are_not(name: str) -> None:
    with pytest.raises(ValidationError, match="invalid_header"):
        Request(url="https://a.example", headers={name: "1"})
