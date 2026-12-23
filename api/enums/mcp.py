"""Enumerations of the MCP slice (spec P3-03)."""

from enum import StrEnum


class McpAuthKind(StrEnum):
    NONE = "none"
    HEADERS = "headers"
    OAUTH = "oauth"


class McpGrant(StrEnum):
    """How an `oauth` server's tokens are obtained."""

    AUTHORIZATION_CODE = "authorization_code"
    CLIENT_CREDENTIALS = "client_credentials"


class McpServerStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    """Connected, but no admin has approved its tools yet."""
    ACTIVE = "active"
    NEEDS_AUTH = "needs_auth"
    """An admin must connect (again) with OAuth; its tools are left out of runs until then."""
    UNREACHABLE = "unreachable"
    """Several runs in a row could not reach it; the next success clears this."""


class McpToolStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DISABLED = "disabled"
    CHANGED = "changed"
    """The definition differs from the approved one; blocked until approved again."""
    REMOVED = "removed"


class McpFailure(StrEnum):
    """Why a server could not be used, as the connector reports it."""

    BLOCKED_ADDRESS = "blocked_address"
    UNAUTHORIZED = "unauthorized"
    INSUFFICIENT_SCOPE = "insufficient_scope"
    HANDSHAKE = "handshake"
    TOO_MANY_TOOLS = "too_many_tools"


class McpAppId(StrEnum):
    """Well-known apps offered as a list; stable, since the Admin UI's texts are named after them."""

    ATLASSIAN = "atlassian"
    GITHUB = "github"
    GMAIL = "gmail"
    GOOGLE_CALENDAR = "google_calendar"
    GOOGLE_DRIVE = "google_drive"
    LINEAR = "linear"
    NOTION = "notion"
