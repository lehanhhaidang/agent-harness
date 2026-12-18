"""Channel connection states, check results, and deployment settings (specs P4-08, P4-12)."""

from enum import StrEnum


class ChannelName(StrEnum):
    """Installed messaging channel plugin identifiers."""

    TELEGRAM = "telegram"
    DISCORD = "discord"


class ChannelSendErrorKind(StrEnum):
    """Failure categories returned by channel plugins to decide retry vs credential health."""

    TEMPORARY = "temporary"
    CREDENTIALS = "credentials"
    REFUSED = "refused"
    UNKNOWN = "unknown"


class ConnectionStatus(StrEnum):
    WORKING = "working"
    NEEDS_ATTENTION = "needs_attention"
    """The platform refused the stored credentials at the last check or send."""


class ChannelErrorKind(StrEnum):
    INVALID_CREDENTIALS = "invalid_credentials"
    UNAVAILABLE = "unavailable"
    """The platform could not be reached; the credentials may still be fine."""


class ChannelReceiveMode(StrEnum):
    WEBHOOK = "webhook"
    POLLING = "polling"
    GATEWAY = "gateway"


class ChannelAccessMode(StrEnum):
    ANYONE = "anyone"
    ALLOWLIST = "allowlist"


class DiscordReplyScope(StrEnum):
    DM_ONLY = "dm_only"
    DM_AND_MENTIONS = "dm_and_mentions"


class ChannelConnectionState(StrEnum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    ERROR = "error"
