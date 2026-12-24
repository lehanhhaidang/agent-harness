"""Settings of the step that answers a waiting webhook (spec W10-08)."""

import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, field_validator

HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+")
HEADER_VALUE = re.compile(r"[\x20-\x7e\xa0-\xff]*")
REFUSED = frozenset(
    {
        "set-cookie",
        "set-cookie2",
        "location",
        "refresh",
        "clear-site-data",
        "strict-transport-security",
        "public-key-pins",
        "service-worker-allowed",
        "x-content-type-options",
        "sourcemap",
        "alt-svc",
        "date",
        "server",
        "connection",
        "keep-alive",
        "proxy-connection",
        "transfer-encoding",
        "trailer",
        "upgrade",
        "te",
    }
)
"""The answer comes from the same origin as the Admin UI, so a workflow may not set what acts on that origin, nor
what belongs to the connection. Neither may it set any `content-` header."""


class RespondWith(StrEnum):
    JSON = "json"
    TEXT = "text"
    EMPTY = "empty"


class Respond(BaseModel, extra="forbid"):
    status: int = Field(default=200, ge=200, le=599, strict=True)
    headers: dict[str, str] = Field(default_factory=dict)
    respond_with: RespondWith = RespondWith.JSON
    body: Any = None

    @field_validator("headers")
    @classmethod
    def check_headers(cls, headers: dict[str, str]) -> dict[str, str]:
        if not all(may_answer_with(name) for name in headers):
            raise ValueError("header_refused")
        return headers

    @field_validator("body")
    @classmethod
    def check_body(cls, body: Any, info: ValidationInfo) -> Any:
        if info.data.get("respond_with") is RespondWith.TEXT and not isinstance(body, str | None):
            raise ValueError("text_required")
        return body


def may_answer_with(header: str) -> bool:
    name = header.lower()
    return bool(HEADER_NAME.fullmatch(header)) and name not in REFUSED and not name.startswith("content-")
