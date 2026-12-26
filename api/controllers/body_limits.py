"""How large a request may be. FastAPI answers 413 past the limit, before the body is held in memory.

A body is read before the dependencies of its handler run, so signing in does not protect a route: every route
has a limit. Most take a few kilobytes and use the default; the ones below take more.
"""

from services.system.contracts import MAX_FILE_MB

MB = 1024 * 1024
DEFAULT_BODY_BYTES = MB
FORM_BYTES = 5 * MB
"""Room for the multipart form around a file."""
UPLOAD_BODY_BYTES = MAX_FILE_MB * MB + FORM_BYTES
"""For a route that takes a file. The workspace's own, smaller limit is checked by the handler."""


def workflow_body_bytes(max_payload_mb: int) -> int:
    """A little over the payload limit, so the workflow service can refuse a body with its own message."""
    return (max_payload_mb + 1) * MB


def tool_import_body_bytes(max_document_bytes: int) -> int:
    """An OpenAPI document travels inside JSON, whose escapes can double it."""
    return 2 * max_document_bytes + MB
