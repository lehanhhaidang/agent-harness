"""Enums for conversations, messages, and chat runs."""

from enum import StrEnum


class MessageStatus(StrEnum):
    """Lifecycle of one question and its answer (one chat run).

    `PENDING` → `RUNNING` → one of `SUCCEEDED`, `FAILED`, `STOPPED`. Terminal states never change.
    A run that needs approval goes `RUNNING` → `WAITING` and back to `RUNNING`, the only step backwards (spec
    P3-07); a waiting run can also be `STOPPED`.
    """

    PENDING = "pending"
    RUNNING = "running"
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    STOPPED = "stopped"


TERMINAL_STATUSES = frozenset({MessageStatus.SUCCEEDED, MessageStatus.FAILED, MessageStatus.STOPPED})


class ChatErrorCode(StrEnum):
    """Stable error codes sent to the widget in `error` events (see docs/CHAT_STREAMING.md)."""

    INVALID_REQUEST = "invalid_request"
    FORBIDDEN = "forbidden"
    RATE_LIMITED = "rate_limited"
    MODEL_UNAVAILABLE = "model_unavailable"
    MODEL_QUOTA_EXCEEDED = "model_quota_exceeded"
    NOT_CONFIGURED = "not_configured"
    TOOL_LIMIT_REACHED = "tool_limit_reached"
    CONTEXT_TOO_LONG = "context_too_long"
    WORKFLOW_FAILED = "workflow_failed"
    INTERNAL_ERROR = "internal_error"


class ToolCallStatus(StrEnum):
    """How one tool call inside a run ended."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
