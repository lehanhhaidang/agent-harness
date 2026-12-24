"""Chat streaming settings. Values are suggested defaults."""

from pydantic import Field
from pydantic_settings import BaseSettings


class ChatSettings(BaseSettings):
    CHAT_STREAM_RETENTION_SECONDS: int = Field(
        default=600, gt=0, description="How long a run's events stay in Redis after its last event."
    )
    CHAT_SSE_PING_SECONDS: int = Field(default=10, gt=0, description="Heartbeat interval of the chat event stream.")
    CHAT_SSE_IDLE_TIMEOUT_SECONDS: int = Field(
        default=300, gt=0, description="Close the event stream after this long without an event from the worker."
    )
    CHAT_RUN_TIMEOUT_SECONDS: int = Field(
        default=300, gt=0, description="A whole chat run, model requests and tool calls together, ends after this."
    )
    CHAT_STALE_RUN_SECONDS: int = Field(
        default=600,
        ge=60,
        description="Running messages older than this stop counting toward the active-run concurrency cap.",
    )
    CHAT_TOOL_TIMEOUT_SECONDS: int = Field(default=30, gt=0, description="One tool call fails after this long.")
    CHAT_MAX_TOOL_CALLS_PER_RUN: int = Field(
        default=10, ge=0, description="Tool calls allowed in one run; the run fails with `tool_limit_reached` past it."
    )
    TOOL_RESULT_MAX_CHARS: int = Field(
        default=20_000, gt=0, description="A tool result is cut to this many characters before the model sees it."
    )
    TOOL_IMPORT_MAX_DOCUMENT_BYTES: int = Field(
        default=1024 * 1024, gt=0, description="Largest OpenAPI document an admin may import (spec P3-04)."
    )
    TOOL_IMPORT_MAX_OPERATIONS: int = Field(
        default=100, gt=0, description="Most operations one OpenAPI import may keep as tools (spec P3-04)."
    )
    APP_TOOL_MAX_DEPTH: int = Field(
        default=2, ge=0, description="How deep apps called as tools may nest below the run a user started (P3-04)."
    )
    WORKFLOW_TOOL_MAX_DEPTH: int = Field(
        default=3, ge=1, description="Agents and workflows that may call one another in a chain (W10-02)."
    )
    APP_MAX_TOOLS: int = Field(default=30, gt=0, description="Tools one app may have attached (P3-06).")
    APP_MAX_KNOWLEDGE_BASES: int = Field(
        default=50, gt=0, description="Maximum knowledge bases one app may attach at once."
    )
    APP_WARN_ABOVE_TOOLS: int = Field(
        default=20, gt=0, description="The readiness list warns above this many enabled tools: models choose worse."
    )
    TOOL_CALLS_PER_MINUTE_CEILING: int = Field(
        default=0,
        ge=0,
        description="Most calls of one tool per end user and minute an admin may allow (0: no ceiling).",
    )
    APPROVAL_ADMIN_TIMEOUT_SECONDS: int = Field(
        default=24 * 3600, gt=0, description="Suggested time for an admin to decide about a tool call (P3-07)."
    )
    APPROVAL_END_USER_TIMEOUT_SECONDS: int = Field(
        default=30 * 60, gt=0, description="Suggested time for the end user to confirm a tool call (P3-07)."
    )
    APPROVAL_MAX_TIMEOUT_SECONDS: int = Field(
        default=7 * 24 * 3600, gt=0, description="Longest time to decide an admin may set for a tool (P3-07)."
    )
    APPROVAL_MAX_PENDING_PER_RUN: int = Field(
        default=10, gt=0, description="Calls of one run that may wait for approval at once; more are refused (P3-07)."
    )
    TOOL_DOWNLOAD_MAX_BYTES: int = Field(
        default=2 * 1024 * 1024,
        gt=0,
        description="Web tools (`fetch_page`, `http_request`) read at most this many bytes of a response.",
    )
