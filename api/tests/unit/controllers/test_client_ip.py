"""The client IP comes from the connection as uvicorn resolved it (spec P2-06 example 17)."""

from starlette.requests import Request

from controllers.widget.client_ip import client_ip


def test_client_ip_is_the_connection_address_and_ignores_the_header() -> None:
    request = Request({"type": "http", "headers": [(b"x-forwarded-for", b"1.1.1.1")], "client": ("203.0.113.7", 5000)})

    assert client_ip(request) == "203.0.113.7"


def test_missing_client_is_unknown() -> None:
    assert client_ip(Request({"type": "http", "headers": [], "client": None})) == "unknown"
