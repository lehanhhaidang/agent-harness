"""Fakes and builders for the tools slice."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx

from enums.providers import FieldType, ProviderErrorKind
from libs.caller import AppId, WorkspaceId
from services.chat.contracts import ToolCall, ToolOutcome
from services.providers.contracts import ConnectionCheck, CredentialValues, FormField
from services.retrieval.contracts import Requester
from services.tools.contracts import (
    ToolContext,
    ToolHints,
    ToolInvocation,
    ToolPluginManifest,
    ToolSpec,
)
from services.tools.custom_contracts import (
    ToolImportNotFoundError,
    ToolImportRecord,
    ToolNameTakenError,
    ToolUrlBlockedError,
)

VALID_KEY = "tool-key-1234567890"

KEYED = ToolPluginManifest(
    name="keyed",
    label="Keyed",
    description="Needs a key.",
    credential_schema=(FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True),),
    tools=(
        ToolSpec(
            name="keyed_lookup",
            label="Lookup",
            description="For people.",
            model_description="For the model.",
            parameters={"type": "object", "properties": {"q": {"type": "string"}}},
            settings_schema=(
                FormField(name="limit", label="Limit", type=FieldType.NUMBER, default="3"),
                FormField(name="mode", label="Mode", type=FieldType.SELECT, options=("a", "b"), required=True),
            ),
            hints=ToolHints(read_only=True),
        ),
    ),
)
OPEN = ToolPluginManifest(
    name="open",
    label="Open",
    description="Needs nothing.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="open_echo",
            label="Echo",
            description="Echo.",
            model_description="Echo the text.",
            parameters={"type": "object"},
            hints=ToolHints(destructive=True),
        ),
    ),
)


@dataclass
class RecordingToolPlugin:
    """A tool plugin that records every invocation and answers `ok`."""

    spec: ToolPluginManifest
    invocations: list[ToolInvocation] = field(default_factory=list)
    checked: list[dict[str, str]] = field(default_factory=list)
    describe: Callable[[ToolContext], str] | None = None
    """The description for a run, when it depends on the run; else the manifest's."""

    @property
    def manifest(self) -> ToolPluginManifest:
        return self.spec

    def invoke(self, invocation: ToolInvocation) -> ToolOutcome:
        self.invocations.append(invocation)
        return ToolOutcome.ok("done")

    def asks(self, invocation: ToolInvocation) -> None:
        return None

    def model_description(self, tool: str, context: ToolContext) -> str:
        if self.describe is not None:
            return self.describe(context)
        return next(s.model_description for s in self.spec.tools if s.name == tool)

    def model_parameters(self, tool: str, context: ToolContext) -> Mapping[str, Any]:
        del context
        return next(s.parameters for s in self.spec.tools if s.name == tool)

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        self.checked.append(dict(credentials))
        if self.spec.credential_schema and credentials.get("api_key") != VALID_KEY:
            return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.AUTH, message="bad key")
        return ConnectionCheck(ok=True)


def context(workspace_id: WorkspaceId | None = None) -> ToolContext:
    return ToolContext(
        workspace_id=workspace_id or WorkspaceId(uuid4()),
        app_id=AppId(uuid4()),
        requester=Requester(),
        run_id=uuid4(),
    )


def invocation(
    tool: str,
    arguments: Mapping[str, Any],
    *,
    settings: Mapping[str, str] | None = None,
    credentials: Mapping[str, str] | None = None,
    ctx: ToolContext | None = None,
) -> ToolInvocation:
    return ToolInvocation(
        tool=tool,
        call=ToolCall(call_id="call-1", arguments=arguments),
        credentials=dict(credentials or {}),
        settings=dict(settings or {}),
        context=ctx or context(),
    )


class MockOutbound:
    """`OutboundHttp` whose clients answer from `handler` and remember every request."""

    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def client(self) -> httpx.Client:
        def record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.handler(request)

        return httpx.Client(transport=httpx.MockTransport(record))

    def async_client(self) -> httpx.AsyncClient:
        raise NotImplementedError


class InMemoryToolImportStore:
    """`ToolImportStore` fake; enforces the unique identifier per workspace like the database."""

    def __init__(self) -> None:
        self.rows: dict[Any, Any] = {}

    def list(self, workspace_id: WorkspaceId) -> list[Any]:
        return sorted((r for r in self.rows.values() if r.workspace_id == workspace_id), key=lambda r: r.identifier)

    def get(self, workspace_id: WorkspaceId, import_id: Any) -> Any:
        row = self.rows.get(import_id)
        if row is None or row.workspace_id != workspace_id:
            raise ToolImportNotFoundError
        return row

    def create(self, workspace_id: WorkspaceId, new: Any) -> Any:
        self._check(workspace_id, new.identifier, new.id)
        self.rows[new.id] = _record(workspace_id, new)
        return self.rows[new.id]

    def replace(self, workspace_id: WorkspaceId, import_id: Any, new: Any) -> Any:
        self.get(workspace_id, import_id)
        self._check(workspace_id, new.identifier, import_id)
        self.rows[import_id] = _record(workspace_id, new)
        return self.rows[import_id]

    def delete(self, workspace_id: WorkspaceId, import_id: Any) -> None:
        if import_id in self.rows and self.rows[import_id].workspace_id == workspace_id:
            del self.rows[import_id]

    def _check(self, workspace_id: WorkspaceId, identifier: str, own: Any) -> None:
        if any(r.identifier == identifier and r.id != own for r in self.list(workspace_id)):
            raise ToolNameTakenError


def _record(workspace_id: WorkspaceId, new: Any) -> ToolImportRecord:
    return ToolImportRecord(
        id=new.id,
        workspace_id=workspace_id,
        source=new.source,
        name=new.name,
        identifier=new.identifier,
        document=new.document,
        server_url=new.server_url,
        operations=new.operations,
        encrypted_auth=new.encrypted_auth,
        http_form=new.http_form,
    )


class AllowAll:
    """`AddressChecker` that refuses only hosts listed in `blocked`."""

    def __init__(self, *blocked: str) -> None:
        self.blocked = blocked
        self.checked: list[str] = []

    def check(self, url: str) -> None:
        self.checked.append(url)
        if any(host in url for host in self.blocked):
            raise ToolUrlBlockedError


class FixedFetcher:
    def __init__(self, text: str = "") -> None:
        self.text = text
        self.fetched: list[str] = []

    def fetch(self, url: str, max_bytes: int) -> str:
        self.fetched.append(url)
        return self.text


@dataclass
class RecordingCaller:
    calls: list[tuple[Any, ToolCall]] = field(default_factory=list)

    def call(self, target: Any, call: ToolCall) -> ToolOutcome:
        self.calls.append((target, call))
        return ToolOutcome.ok("called")
