"""Process-wide logging setup."""

import logging

import httpx

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
QUIET_LIBRARIES = ("trafilatura", "htmldate", "courlan")
"""Page-text extraction logs every page it cannot parse as an error; the web tool falls back instead."""
HTTP_CLIENTS = ("httpx", "httpx2")
"""Libraries that log the URL of every request."""


def configure_logging(level: str) -> None:
    logging.basicConfig(level=level.upper(), format=LOG_FORMAT, force=True)
    for name in QUIET_LIBRARIES:
        logging.getLogger(name).setLevel(logging.CRITICAL)
    for name in HTTP_CLIENTS:
        logging.getLogger(name).addFilter(_hide_url_paths)


def _hide_url_paths(record: logging.LogRecord) -> bool:
    """Keep only the server of a logged URL: Telegram puts the bot token in the path, other services a key in the
    query."""
    if isinstance(record.args, tuple):
        record.args = tuple(_server(arg) if "://" in str(arg) else arg for arg in record.args)
    return True


def _server(url: object) -> str:
    try:
        parsed = httpx.URL(str(url))
    except httpx.InvalidURL:
        return "[hidden]"
    return f"{parsed.scheme}://{parsed.host}/..."
