"""What the process log may show about outgoing requests."""

import logging
from collections.abc import Iterator

import httpx
import pytest

from extensions.logging_setup import HTTP_CLIENTS, configure_logging


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    filters = {name: logging.getLogger(name).filters[:] for name in HTTP_CLIENTS}
    yield
    root.handlers[:], root.level = handlers, level
    for name, kept in filters.items():
        logging.getLogger(name).filters[:] = kept


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        ("https://api.telegram.org/bot123:SECRET/sendMessage", "https://api.telegram.org/..."),
        ("https://user:SECRET@example.com/search?key=SECRET", "https://example.com/..."),
    ],
)
def test_a_logged_request_shows_its_server_and_status_but_no_secret(
    url: str, shown: str, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO")
    transport = httpx.MockTransport(lambda _: httpx.Response(200))

    with httpx.Client(transport=transport) as client:
        client.post(url)

    logged = capsys.readouterr().err
    assert f'HTTP Request: POST {shown} "HTTP/1.1 200 OK"' in logged
    assert "SECRET" not in logged
