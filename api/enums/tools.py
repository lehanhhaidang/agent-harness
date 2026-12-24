"""Enumerations of the tools slice."""

from enum import StrEnum


class ToolSource(StrEnum):
    """Where a tool comes from."""

    NATIVE = "native"
    OPENAPI = "openapi"
    HTTP = "http"
    APP = "app"
    MCP = "mcp"
    WORKFLOW = "workflow"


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
    TOOL_NOT_ALLOWED = "tool_not_allowed"
    """The model called a tool it was not offered."""
    TOOL_RATE_LIMITED = "tool_rate_limited"
    TOOL_UNAVAILABLE = "tool_unavailable"
    """The call was approved, but the tool can no longer run (a missing credential, an unreachable server)."""
    TOOL_OUTCOME_UNKNOWN = "tool_outcome_unknown"
    """An earlier attempt died during the call, so the action may or may not have happened."""
    APPROVAL_REJECTED = "approval_rejected"
    APPROVAL_EXPIRED = "approval_expired"
    APPROVAL_NOT_SUPPORTED_IN_APP_TOOL = "approval_not_supported_in_app_tool"
    """The call needs approval inside an app called as a tool, which cannot pause."""
    TOO_MANY_APPROVALS = "too_many_approvals"
    INVALID_INPUT_REQUEST = "invalid_input_request"
    ADMIN_TOOL_NOT_ALLOWED = "admin_tool_not_allowed"
    """An admin tool was called by someone who is not, or no longer, an owner or admin chatting in the console."""
    ADMIN_TOOL_OWN_APP = "admin_tool_own_app"
    """An admin tool was asked to change the app its own run belongs to (spec P4-02, item 9)."""
    ADMIN_TOOL_FAILED = "admin_tool_failed"
    """The use case refused the change; the text says why, as the Admin UI would."""
    """`ask_user` was called with a question that cannot be asked (spec P4-01, item 9)."""
    APP_TOOL_LOOP = "app_tool_loop"
    APP_TOOL_DEPTH_EXCEEDED = "app_tool_depth_exceeded"
    APP_TOOL_FAILED = "app_tool_failed"
    WORKFLOW_TOOL_LOOP = "workflow_tool_loop"
    WORKFLOW_TOOL_DEPTH_EXCEEDED = "workflow_tool_depth_exceeded"
    WORKFLOW_BUSY = "workflow_busy"
    """Too many runs of the workflow wait already; none was started."""
    WORKFLOW_UNAVAILABLE = "workflow_unavailable"
    """The workflow was turned off after the tool was offered."""
    WORKFLOW_FAILED = "workflow_failed"
    WORKFLOW_STOPPED = "workflow_stopped"
    WORKFLOW_WAIT_NOT_SUPPORTED = "workflow_wait_not_supported"
    """The tool waits for a workflow inside an agent called as a tool, which cannot pause."""
    TOOL_ERROR = "tool_error"
    TOOL_TIMEOUT = "tool_timeout"


class AdminToolGroup(StrEnum):
    """How much confirmation an admin tool needs (spec P4-02). Set by native manifests only, never by MCP servers."""

    READ = "read"
    """Changes nothing: runs at once."""
    CHANGE = "change"
    """Creates or changes something reversible: asks the person chatting unless the admin turned that off."""
    SENSITIVE = "sensitive"
    """Touches live users, access, or public exposure: always asks."""
    FORM = "form"
    """Asks its own form, with a secret field, which is the confirmation (`save_provider_key`)."""
