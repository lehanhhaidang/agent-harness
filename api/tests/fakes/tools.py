"""Fakes and builders for the tools slice."""

from collections.abc import Mapping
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

    @property
    def manifest(self) -> ToolPluginManifest:
        return self.spec

    def invoke(self, invocation: ToolInvocation) -> ToolOutcome:
        self.invocations.append(invocation)
        return ToolOutcome.ok("done")

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        self.checked.append(dict(credentials))
        if self.spec.credential_schema and credentials.get("api_key") != VALID_KEY:
            return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.AUTH, message="bad key")
        return ConnectionCheck(ok=True)


def context(role_ids: tuple[Any, ...] = (), workspace_id: WorkspaceId | None = None) -> ToolContext:
    return ToolContext(
        workspace_id=workspace_id or WorkspaceId(uuid4()),
        app_id=AppId(uuid4()),
        requester=Requester(role_ids=role_ids),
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
