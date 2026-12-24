"""Records, ports, and errors of the tools slice (spec P3-02).

A native tool plugin groups tools under one manifest: one credential form for the plugin, and
per tool the arguments the model fills (`parameters`, a JSON schema) and the values the admin
fills when the tool is attached to an app (`settings_schema`). Plugins never read settings or
the database; they receive decrypted credentials and the admin's settings with each call.

Invariant (the harness's central one, for tools): a tool acts only with what the run's caller
may do. `ToolContext.requester` carries the caller's verified roles, and tools that read
knowledge search with exactly those roles.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from enums.tools import AdminToolGroup, ToolSource
from libs.caller import AppId, WorkspaceId
from services.chat.contracts import InputAsk, RunTool, ToolCall, ToolOutcome
from services.providers.contracts import ConnectionCheck, CredentialValues, FormField
from services.retrieval.contracts import Requester

# ---------- manifests ----------


@dataclass(frozen=True, slots=True)
class ToolHints:
    """Untrusted hints, like MCP annotations: they seed suggested defaults and never decide approval."""

    read_only: bool = False
    destructive: bool = False


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    """Unique across every plugin; the name the model calls."""
    label: str
    description: str
    """For people (the Admin UI)."""
    model_description: str
    """What the model reads to decide when and how to call the tool."""
    parameters: Mapping[str, Any]
    """JSON schema (an object) of the arguments the model fills."""
    settings_schema: tuple[FormField, ...] = ()
    """Values the admin sets per app; the model never sees or changes them."""
    hints: ToolHints = field(default_factory=ToolHints)
    admin: AdminToolGroup | None = None
    """Set on admin tools only (spec P4-02): they run only in the console and the playground."""


@dataclass(frozen=True, slots=True)
class ToolPluginManifest:
    name: str
    label: str
    description: str
    credential_schema: tuple[FormField, ...]
    tools: tuple[ToolSpec, ...]


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ToolContext:
    """Who a run acts for, from verified run state only (never from the model's arguments)."""

    workspace_id: WorkspaceId
    app_id: AppId
    requester: Requester
    run_id: UUID
    settings: Mapping[str, str] = field(default_factory=dict)
    """What the admin set for a workspace-defined tool on this agent."""


@dataclass(frozen=True, slots=True)
class ToolInvocation:
    tool: str
    call: ToolCall
    credentials: CredentialValues
    """Decrypted; empty for a plugin without a credential form."""
    settings: Mapping[str, str]
    context: ToolContext


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """One tool as the registry describes it, whatever its source."""

    name: str
    description: str
    parameters: Mapping[str, Any]
    source: ToolSource
    plugin: str
    """What provides it: a native plugin's name, or the id of the import, MCP server, or app tool."""
    hints: ToolHints
    admin: AdminToolGroup | None = None
    """Set on native admin tools only (spec P4-02)."""

    @property
    def fingerprint(self) -> str:
        """Changes when what the model reads about the tool changes."""
        content = json.dumps([self.description, self.parameters], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class ToolPluginSummary:
    manifest: ToolPluginManifest
    configured: bool
    """Credentials are saved, or the plugin needs none."""


# ---------- errors ----------


class ToolsError(Exception):
    """Base error of the tools slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class UnknownToolPluginError(ToolsError):
    message = "This tool plugin is not installed."


class UnknownToolError(ToolsError):
    message = "This tool does not exist."


class InvalidToolSettingsError(ToolsError):
    message = "Some tool settings are missing or invalid."


class ToolCredentialsNotConfiguredError(ToolsError):
    message = "This tool plugin has no saved credentials."


# ---------- ports ----------


class ToolPlugin(Protocol):
    @property
    def manifest(self) -> ToolPluginManifest: ...

    def invoke(self, invocation: ToolInvocation) -> ToolOutcome:
        """Run one call of one of the plugin's tools.

        Never raises for expected failures (bad arguments, missing credentials, refused
        addresses, upstream errors): returns `ToolOutcome.error` with a `ToolErrorCode`. Never puts
        credentials or secret settings in the result.
        """
        ...

    def asks(self, invocation: ToolInvocation) -> InputAsk | ToolOutcome | None:
        """What this call must ask the person chatting before it runs, or why it cannot be asked (spec P4-01).

        None to run it now. Called again with `invocation.call.answer` once answered. Cheap and without I/O.
        Only harness tools may ask for secret fields, each naming a registered secret handler.
        """
        ...

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        """One minimal real call with these credentials. Never raises for upstream failures.

        A plugin without credentials reports `ok`.
        """
        ...

    def model_description(self, tool: str, context: ToolContext) -> str:
        """What the model reads about `tool` in the run of `context`, asked once when the run's tools are built.

        The manifest's `model_description` unless the plugin adapts it to the run, as the knowledge
        tool lists the bases the caller may read. Must name nothing the run's caller may not reach.
        """
        ...

    def model_parameters(self, tool: str, context: ToolContext) -> Mapping[str, Any]:
        """The JSON schema of `tool`'s arguments in the run of `context`, asked once like `model_description`.

        The manifest's `parameters` unless the plugin offers arguments only some runs can use.
        """
        ...


class ToolPluginCatalog(Protocol):
    def all(self) -> list[ToolPlugin]: ...

    def get(self, name: str) -> ToolPlugin:
        """Raises `UnknownToolPluginError`."""
        ...

    def plugin_of(self, tool: str) -> ToolPlugin:
        """The plugin that owns `tool`. Raises `UnknownToolError`."""
        ...


class CustomTools(Protocol):
    """Tools the workspace defined itself: OpenAPI imports and HTTP tools (spec P3-04)."""

    def definitions(self, workspace_id: WorkspaceId) -> Sequence[ToolDefinition]: ...

    def run_tool(self, tool: str, context: ToolContext) -> RunTool | None:
        """The named tool for one run, or None when the workspace has no such tool."""
        ...
