"""Enums for provider plugins and their configuration forms."""

from enum import StrEnum


class FieldType(StrEnum):
    """Kind of form field a plugin declares. The Admin UI renders one widget per kind."""

    TEXT = "text"
    SECRET = "secret"
    NUMBER = "number"
    SELECT = "select"
    BOOLEAN = "boolean"


class ProviderErrorKind(StrEnum):
    """Categories every plugin maps provider failures to. Fallback and load balancing rely on them."""

    AUTH = "auth"
    RATE_LIMIT = "rate_limit"
    QUOTA = "quota"
    INVALID_REQUEST = "invalid_request"
    UNAVAILABLE = "unavailable"
    BLOCKED_ADDRESS = "blocked_address"
    """The endpoint is on an address the outbound policy denies (private, loopback, metadata)."""
