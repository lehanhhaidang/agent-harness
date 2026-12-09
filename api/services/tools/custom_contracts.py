"""Records, ports, and errors of custom tools: OpenAPI imports and HTTP tools (spec P3-04, items 1-8).

An HTTP tool is stored as a one-operation OpenAPI import, so both share one parser, one store,
and one executor.

Invariants:
- Tool names are unique in a workspace: `<identifier>__<operationId>` for imports and
  `http__<name>` for HTTP tools, made model-safe (`[a-zA-Z0-9_-]`, at most 64 characters).
- Auth values are stored encrypted, bound to the workspace and the import, and the model never
  sees them; a parameter with the same name as the auth header or query parameter is removed
  from the model's schema.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, NewType, Protocol
from uuid import UUID

from enums.tools import ApiAuthType, BodyKind, ParameterLocation, ToolSource
from libs.caller import WorkspaceId
from services.chat.contracts import ToolCall, ToolOutcome
from services.tools.contracts import ToolHints, ToolsError

ToolImportId = NewType("ToolImportId", UUID)

# ---------- parsed documents ----------


@dataclass(frozen=True, slots=True)
class Operation:
    """One operation of an API, as the model calls it."""

    operation_id: str
    method: str
    """Upper case: GET, POST, PUT, PATCH, DELETE, HEAD, or OPTIONS."""
    path: str
    description: str
    parameters: Mapping[str, Any]
    """JSON schema object the model fills: parameters by name, and `body` for a request body."""
    locations: Mapping[str, ParameterLocation]
    """Where each non-body parameter goes."""
    body: BodyKind | None
    hints: ToolHints
    public: bool
    """True when the operation's `security` is an empty list: no auth is added."""
    fingerprint: str
    """Hash of method, path, description, and parameters, to tell changed operations apart."""


@dataclass(frozen=True, slots=True)
class ParsedApi:
    title: str
    description: str
    server_url: str | None
    """The first server (OpenAPI 3) or scheme, host, and base path (Swagger 2.0); None when absent."""
    operations: tuple[Operation, ...]
    warnings: tuple[str, ...] = ()


# ---------- auth ----------


@dataclass(frozen=True, slots=True)
class ApiAuth:
    type: ApiAuthType = ApiAuthType.NONE
    location: ParameterLocation | None = None
    """For `api_key`: `header` or `query`."""
    name: str = ""
    """For `api_key`: the header or query parameter name."""
    value: str = ""
    """The key for `api_key`, the token for `bearer`, the password for `basic`."""
    username: str = ""

    @property
    def secret_names(self) -> frozenset[str]:
        """Parameter names the model must not fill, because auth sets them."""
        if self.type is ApiAuthType.API_KEY and self.name:
            return frozenset({self.name.lower()})
        if self.type in (ApiAuthType.BEARER, ApiAuthType.BASIC):
            return frozenset({"authorization"})
        return frozenset()


# ---------- stored imports ----------


@dataclass(frozen=True, slots=True)
class ToolImportRecord:
    id: ToolImportId
    workspace_id: WorkspaceId
    source: ToolSource
    """`openapi` or `http`."""
    name: str
    identifier: str
    document: str
    """The document as the admin gave it (an HTTP tool's generated document)."""
    server_url: str
    operations: tuple[Operation, ...]
    """Only the operations the admin kept."""
    encrypted_auth: str | None
    http_form: Mapping[str, Any] | None = None
    """An HTTP tool's form as submitted, to edit it again; None for an import."""


@dataclass(frozen=True, slots=True)
class NewToolImport:
    id: ToolImportId
    """Chosen by the service, so auth can be encrypted bound to it before the row exists."""
    source: ToolSource
    name: str
    identifier: str
    document: str
    server_url: str
    operations: tuple[Operation, ...]
    encrypted_auth: str | None
    http_form: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ImportedTool:
    """One tool of an import, as the registry lists it."""

    name: str
    operation: Operation
    source: ToolSource
    import_id: ToolImportId


@dataclass(frozen=True, slots=True)
class OperationDiff:
    added: tuple[Operation, ...] = ()
    changed: tuple[Operation, ...] = ()
    removed: tuple[str, ...] = ()
    """Operation ids kept before and missing from the new document."""
    unchanged: tuple[Operation, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportPreview:
    api: ParsedApi
    tool_names: Mapping[str, str] = field(default_factory=dict)
    """Operation id → the tool name it would get."""


# ---------- HTTP tool form ----------


@dataclass(frozen=True, slots=True)
class HttpToolParameter:
    name: str
    type: str
    """`string`, `number`, `integer`, or `boolean`."""
    description: str = ""
    required: bool = False
    location: str = "query"
    """`path`, `query`, `header`, or `body`."""


@dataclass(frozen=True, slots=True)
class HttpToolForm:
    name: str
    description: str
    method: str
    url: str
    parameters: tuple[HttpToolParameter, ...] = ()
    headers: Mapping[str, str] = field(default_factory=dict)


# ---------- errors ----------


class OpenApiInvalidError(ToolsError):
    message = "The document is not a valid OpenAPI or Swagger document."

    def __init__(self, messages: Sequence[str]) -> None:
        super().__init__(f"{self.message} {' '.join(messages[:3])}".strip())
        self.messages = tuple(messages)


class OpenApiNoOperationsError(ToolsError):
    message = "No operation is left to save."


class OpenApiTooManyOperationsError(ToolsError):
    message = "The document has more operations than the limit."


class OpenApiTooLargeError(ToolsError):
    message = "The document is larger than the limit."


class OpenApiFetchError(ToolsError):
    message = "The document could not be fetched from this URL."


class ToolUrlBlockedError(ToolsError):
    message = "This address is not allowed: it points to a private or internal network."


class HttpToolInvalidError(ToolsError):
    message = "The HTTP tool is not valid."


class ToolImportNotFoundError(ToolsError):
    message = "This tool import does not exist."


class ToolNameTakenError(ToolsError):
    message = "Another tool in this workspace already uses this name."


class InvalidAuthError(ToolsError):
    message = "The auth settings are missing values."


# ---------- ports ----------


class OpenApiReader(Protocol):
    def read(self, text: str) -> ParsedApi:
        """Parse JSON or YAML, refuse external `$ref`s, validate, and list the operations.

        Raises `OpenApiInvalidError`. Never fetches anything.
        """
        ...


class DocumentFetcher(Protocol):
    def fetch(self, url: str, max_bytes: int) -> str:
        """The document at `url`, through the guarded client. Raises `ToolUrlBlockedError` or `OpenApiFetchError`."""
        ...


class AddressChecker(Protocol):
    def check(self, url: str) -> None:
        """Raises `ToolUrlBlockedError` when the URL's host is an internal address or the URL is not http(s)."""
        ...


class ToolImportStore(Protocol):
    """Every method is scoped to one workspace."""

    def list(self, workspace_id: WorkspaceId) -> list[ToolImportRecord]: ...

    def get(self, workspace_id: WorkspaceId, import_id: ToolImportId) -> ToolImportRecord:
        """Raises `ToolImportNotFoundError`."""
        ...

    def create(self, workspace_id: WorkspaceId, new: NewToolImport) -> ToolImportRecord:
        """Raises `ToolNameTakenError` when the identifier is taken in the workspace."""
        ...

    def replace(self, workspace_id: WorkspaceId, import_id: ToolImportId, new: NewToolImport) -> ToolImportRecord:
        """Raises `ToolImportNotFoundError` or `ToolNameTakenError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, import_id: ToolImportId) -> None: ...


IDEMPOTENCY_HEADER = "idempotency-key"


def idempotency_parameter(operation: Operation) -> str | None:
    """The name of the header parameter that takes an idempotency key, if the API declares one."""
    headers = (name for name, location in operation.locations.items() if location is ParameterLocation.HEADER)
    return next((name for name in headers if name.lower() == IDEMPOTENCY_HEADER), None)


def model_parameters(operation: Operation) -> Mapping[str, Any]:
    """What the model fills. The idempotency key is ours to fill, so the model is not asked for it."""
    name, schema = idempotency_parameter(operation), operation.parameters
    if name is None:
        return schema
    left = {k: v for k, v in schema.get("properties", {}).items() if k != name}
    return {**schema, "properties": left, "required": [r for r in schema.get("required", []) if r != name]}


@dataclass(frozen=True, slots=True)
class CallTarget:
    """Everything one tool call needs besides the model's arguments, from validated stored state."""

    server_url: str
    operation: Operation
    auth: ApiAuth
    fixed_headers: Mapping[str, str] = field(default_factory=dict)
    """An HTTP tool's fixed headers; the model never sees them."""
    fixed_query: Mapping[str, str] = field(default_factory=dict)
    """An HTTP tool's fixed query values from its URL, such as `?v=2`."""


class OperationCaller(Protocol):
    def call(self, target: CallTarget, call: ToolCall) -> ToolOutcome:
        """Validate the arguments against the operation's schema and send one request through the guarded
        client. Never raises for expected failures."""
        ...
