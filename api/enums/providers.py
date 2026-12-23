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
    CONTEXT_TOO_LONG = "context_too_long"
    """The input is longer than the model accepts."""
    BLOCKED_ADDRESS = "blocked_address"
    """The endpoint is on an address the outbound policy denies (private, loopback, metadata)."""


class EmbeddingPurpose(StrEnum):
    """Why texts are embedded. Some providers embed queries and documents differently."""

    DOCUMENT = "document"
    QUERY = "query"


class EmbeddingAvailability(StrEnum):
    """Whether a workspace can embed with a provider, decided without calling it."""

    READY = "ready"
    UNSUPPORTED = "unsupported"
    """No embedding plugin by that name."""
    NOT_CONFIGURED = "not_configured"
    """The provider has no saved credentials in the workspace."""


class ManagedModelKind(StrEnum):
    """What a model lent by the system admin is for."""

    CHAT = "chat"
    EMBEDDING = "embedding"
    RERANK = "rerank"


class ManagedModelUseKind(StrEnum):
    AGENT = "agent"
    KNOWLEDGE_BASE = "knowledge_base"
    WORKFLOW = "workflow"
