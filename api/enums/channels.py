"""Channel connection states and check results (spec P4-08)."""

from enum import StrEnum


class ConnectionStatus(StrEnum):
    WORKING = "working"
    NEEDS_ATTENTION = "needs_attention"
    """The platform refused the stored credentials at the last check or send."""


class ChannelErrorKind(StrEnum):
    INVALID_CREDENTIALS = "invalid_credentials"
    UNAVAILABLE = "unavailable"
    """The platform could not be reached; the credentials may still be fine."""
