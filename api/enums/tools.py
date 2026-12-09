"""Enumerations of the tools slice."""

from enum import StrEnum


class ToolSource(StrEnum):
    """Where a tool comes from. Step 3 of P3 adds MCP servers."""

    NATIVE = "native"
    OPENAPI = "openapi"
    HTTP = "http"
    APP = "app"


class ParameterLocation(StrEnum):
    """Where an OpenAPI parameter goes in the request (cookie parameters are not supported)."""

    PATH = "path"
    QUERY = "query"
    HEADER = "header"


class BodyKind(StrEnum):
    JSON = "json"
    FORM = "form"


class ApiAuthType(StrEnum):
    """How a call to an imported API or HTTP tool authenticates (spec P3-04, item 6)."""

    NONE = "none"
    API_KEY = "api_key"
    BEARER = "bearer"
    BASIC = "basic"


class ToolErrorCode(StrEnum):
    """Stable codes a tool returns to the model and records on the call (spec P3-02, item 13)."""

    INVALID_ARGUMENTS = "invalid_arguments"
    CREDENTIALS_MISSING = "credentials_missing"
    HOST_NOT_ALLOWED = "host_not_allowed"
    BLOCKED_ADDRESS = "blocked_address"
    UNSUPPORTED_CONTENT = "unsupported_content"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"
    UPSTREAM_AUTHENTICATION = "upstream_authentication"
    UPSTREAM_RATE_LIMITED = "upstream_rate_limited"
    UPSTREAM_INVALID_REQUEST = "upstream_invalid_request"
    NOT_FOUND = "not_found"
    RECIPIENT_NOT_ALLOWED = "recipient_not_allowed"
    RECIPIENT_REJECTED = "recipient_rejected"
    APP_TOOL_LOOP = "app_tool_loop"
    APP_TOOL_DEPTH_EXCEEDED = "app_tool_depth_exceeded"
    APP_TOOL_FAILED = "app_tool_failed"
