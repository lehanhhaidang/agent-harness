"""Tool use cases: list plugins, manage encrypted tool credentials, and build runnable tools."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from enums.tools import ToolErrorCode, ToolSource
from libs.caller import AdminCaller, WorkspaceId
from services.chat.contracts import InputAsk, RunTool, ToolCall, ToolOutcome
from services.providers.contracts import (
    ConnectionCheck,
    CredentialCipher,
    CredentialStore,
    CredentialValues,
    FormField,
    InvalidCredentialsInputError,
    MaskedCredentials,
)
from services.providers.credentials import mask_values, merge_and_validate
from services.tools.contracts import (
    CustomTools,
    InvalidToolSettingsError,
    ToolContext,
    ToolCredentialsNotConfiguredError,
    ToolDefinition,
    ToolInvocation,
    ToolPlugin,
    ToolPluginCatalog,
    ToolPluginSummary,
    ToolSpec,
    UnknownToolError,
)

CREDENTIALS_MISSING_TEXT = "This tool is not set up: its credentials are missing. Tell the user it is unavailable."


@dataclass(frozen=True, slots=True)
class ToolService:
    """Every admin (owner or admin) may list tools and manage tool credentials.

    Invariants:
    - Credentials are stored encrypted, bound to their workspace and plugin, and never returned unmasked.
    - Stored values always satisfy the plugin's credential schema.
    - A built tool decrypts credentials only for the workspace in its context.
    """

    catalog: ToolPluginCatalog
    store: CredentialStore
    cipher: CredentialCipher
    custom: Sequence[CustomTools] = ()
    """Workspace-defined tools (imports, HTTP tools, apps); their names contain `__`, native ones never do."""
    custom_settings: Mapping[str, tuple[FormField, ...]] = field(default_factory=dict)
    """What an admin may set per agent for workspace-defined tools, by the start of their names."""

    def list_plugins(self, caller: AdminCaller) -> list[ToolPluginSummary]:
        """Installed plugins, without the admin tools only the Setup Agent uses (spec AC-00, item 17a)."""
        configured = self.store.configured_providers(caller.workspace_id)
        return [
            ToolPluginSummary(
                manifest=p.manifest,
                configured=not p.manifest.credential_schema or p.manifest.name in configured,
            )
            for p in self.catalog.all()
            if not any(spec.admin is not None for spec in p.manifest.tools)
        ]

    def definitions(self, workspace_id: WorkspaceId | None = None) -> list[ToolDefinition]:
        """Every tool of every installed plugin, then the workspace's own tools when `workspace_id` is given."""
        native = [_definition(p, spec) for p in self.catalog.all() for spec in p.manifest.tools]
        if workspace_id is None:
            return native
        return [*native, *(d for source in self.custom for d in source.definitions(workspace_id))]

    def settings_schema(self, tool: str) -> tuple[FormField, ...]:
        """The values an admin sets per app for a tool; of those the workspace defined itself, only the kinds in
        `custom_settings` have any."""
        try:
            plugin = self.catalog.plugin_of(tool)
        except UnknownToolError:
            return next((s for start, s in self.custom_settings.items() if tool.startswith(start)), ())
        return next(s.settings_schema for s in plugin.manifest.tools if s.name == tool)

    def unconfigured_plugins(self, workspace_id: WorkspaceId) -> frozenset[str]:
        """Names of native plugins whose tools cannot run because the workspace saved no credentials for them."""
        configured = self.store.configured_providers(workspace_id)
        needing = (p.manifest for p in self.catalog.all() if p.manifest.credential_schema)
        return frozenset(m.name for m in needing if m.name not in configured)

    def get_credentials(self, caller: AdminCaller, plugin: str) -> MaskedCredentials:
        """Raises `UnknownToolPluginError` or `ToolCredentialsNotConfiguredError`."""
        manifest = self.catalog.get(plugin).manifest
        values = self._load(caller.workspace_id, plugin)
        if values is None:
            raise ToolCredentialsNotConfiguredError
        return MaskedCredentials(provider=plugin, values=mask_values(manifest.credential_schema, values))

    def save_credentials(self, caller: AdminCaller, plugin: str, submitted: Mapping[str, str]) -> MaskedCredentials:
        """Validate, keep stored secrets echoed masked, encrypt, store.

        Raises `UnknownToolPluginError` or `InvalidCredentialsInputError`.
        """
        schema = self.catalog.get(plugin).manifest.credential_schema
        values = merge_and_validate(schema, submitted, self._load(caller.workspace_id, plugin))
        encrypted = self.cipher.encrypt(json.dumps(values), _context(caller.workspace_id, plugin))
        self.store.save(caller.workspace_id, plugin, encrypted)
        return MaskedCredentials(provider=plugin, values=mask_values(schema, values))

    def delete_credentials(self, caller: AdminCaller, plugin: str) -> None:
        """Raises `UnknownToolPluginError`."""
        self.catalog.get(plugin)
        self.store.delete(caller.workspace_id, plugin)

    def check_connection(
        self, caller: AdminCaller, plugin: str, submitted: Mapping[str, str] | None = None
    ) -> ConnectionCheck:
        """Check unsaved values when `submitted` is given (masked secrets resolve to stored ones), else stored ones.

        Raises `UnknownToolPluginError`, `InvalidCredentialsInputError`, or `ToolCredentialsNotConfiguredError`.
        """
        found = self.catalog.get(plugin)
        schema = found.manifest.credential_schema
        existing = self._load(caller.workspace_id, plugin)
        if submitted is not None:
            values: CredentialValues = merge_and_validate(schema, submitted, existing)
        elif existing is not None or not schema:
            values = dict(existing or {})
        else:
            raise ToolCredentialsNotConfiguredError
        return found.check_connection(values)

    def run_tool(self, tool: str, settings: Mapping[str, str], context: ToolContext) -> RunTool:
        """A tool for one run of the agent, with the admin's `settings` for it.

        Its description and parameters are the plugin's for this run (`ToolPlugin.model_description`,
        `model_parameters`), so they may depend on the caller.
        Credentials are decrypted here, for `context.workspace_id` only. A tool whose plugin needs
        credentials that are not saved is still built; each call returns `credentials_missing`.
        Raises `UnknownToolError` or `InvalidToolSettingsError`.
        """
        try:
            plugin = self.catalog.plugin_of(tool)
        except UnknownToolError:
            given = replace(context, settings=settings)
            for source in self.custom:
                custom = source.run_tool(tool, given)
                if custom is not None:
                    return custom
            raise
        spec = next(s for s in plugin.manifest.tools if s.name == tool)
        try:
            checked = merge_and_validate(spec.settings_schema, settings, None)
        except InvalidCredentialsInputError as error:
            raise InvalidToolSettingsError(error.message) from error
        credentials = self._load(context.workspace_id, plugin.manifest.name)
        missing = bool(plugin.manifest.credential_schema) and credentials is None

        def invoke(call: ToolCall) -> ToolOutcome:
            if missing:
                return ToolOutcome.error(ToolErrorCode.CREDENTIALS_MISSING, CREDENTIALS_MISSING_TEXT)
            return plugin.invoke(ToolInvocation(tool, call, credentials or {}, checked, context))

        def asks(call: ToolCall) -> InputAsk | ToolOutcome | None:
            return None if missing else plugin.asks(ToolInvocation(tool, call, credentials or {}, checked, context))

        description = plugin.model_description(tool, context)
        return RunTool(
            name=spec.name,
            description=description,
            parameters=plugin.model_parameters(tool, context),
            invoke=invoke,
            asks=asks,
            admin=spec.admin,
        )

    def _load(self, workspace_id: WorkspaceId, plugin: str) -> CredentialValues | None:
        encrypted = self.store.get(workspace_id, plugin)
        if encrypted is None:
            return None
        decoded = json.loads(self.cipher.decrypt(encrypted, _context(workspace_id, plugin)))
        return {str(k): str(v) for k, v in decoded.items()}


def _definition(plugin: ToolPlugin, spec: ToolSpec) -> ToolDefinition:
    return ToolDefinition(
        name=spec.name,
        description=spec.model_description,
        parameters=spec.parameters,
        source=ToolSource.NATIVE,
        plugin=plugin.manifest.name,
        hints=spec.hints,
        admin=spec.admin,
    )


def _context(workspace_id: WorkspaceId, plugin: str) -> str:
    return f"tool-credentials:{workspace_id}:{plugin}"
