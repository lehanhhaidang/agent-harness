"""A workflow started by a stream of server-sent events: the Start step's `sse` settings (spec W11-07)."""

import json
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError, field_validator

from enums.workflows import NodeType

MAX_URL = 2000


class EventTrigger(BaseModel, extra="forbid", frozen=True):
    url: str = Field(max_length=MAX_URL)
    credential_id: UUID | None = None

    @field_validator("url")
    @classmethod
    def _is_address(cls, url: str) -> str:
        parts = urlsplit(url.strip())
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError("not an http address")
        if "@" in parts.netloc:
            raise ValueError("a secret belongs in a credential")
        return url.strip()


def event_trigger(raw: Mapping[str, Any]) -> EventTrigger | None:
    """The settings of a stored graph that was published, so checked; None when no stream starts it."""
    start = next((node for node in raw.get("nodes", []) if node.get("type") == NodeType.START), {})
    settings = start.get("settings") or {}
    return None if settings.get("sse") is None else EventTrigger.model_validate(settings["sse"])


def is_event_trigger(raw: Any) -> bool:
    try:
        EventTrigger.model_validate(raw)
    except ValidationError:
        return False
    return True


def event_body(data: str) -> dict[str, Any]:
    """`start.body` for the data of an event. Raises `ValueError` when it is not JSON."""
    value = json.loads(data)
    return value if isinstance(value, dict) else {"value": value}
