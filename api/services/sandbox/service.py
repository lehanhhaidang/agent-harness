"""Choosing a code sandbox and running code in it (spec P3-05, items 2-7)."""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from enums.sandbox import SandboxErrorCode
from libs.caller import AdminCaller, WorkspaceId
from services.providers.contracts import (
    ConnectionCheck,
    CredentialCipher,
    CredentialsNotConfiguredError,
    CredentialStore,
    CredentialValues,
)
from services.providers.credentials import mask_values, merge_and_validate
from services.sandbox.contracts import (
    CodeSandbox,
    CodeSandboxCatalog,
    InvalidSandboxSettingsError,
    RunResult,
    SandboxLimits,
    SandboxManifest,
    SandboxRun,
    SandboxSettings,
    SandboxSettingsStore,
    UnknownSandboxProviderError,
)

MAX_CODE_CHARS = 100_000


@dataclass(frozen=True, slots=True)
class SandboxProviderView:
    manifest: SandboxManifest
    configured: bool
    credentials: Mapping[str, str]
    """Masked."""


@dataclass(frozen=True, slots=True)
class SandboxView:
    settings: SandboxSettings
    ceilings: SandboxLimits
    providers: tuple[SandboxProviderView, ...]


@dataclass(frozen=True, slots=True)
class CodeSandboxService:
    """Every admin (owner or admin) may choose the sandbox.

    Invariants: limits never exceed the operator's ceilings, also when a ceiling was lowered after saving;
    credentials are stored encrypted per workspace and provider and only returned masked.
    """

    catalog: CodeSandboxCatalog
    store: SandboxSettingsStore
    credentials: CredentialStore
    cipher: CredentialCipher
    ceilings: SandboxLimits

    def view(self, caller: AdminCaller) -> SandboxView:
        providers = tuple(self._provider_view(caller.workspace_id, p) for p in self.catalog.all())
        return SandboxView(self._settings(caller.workspace_id), self.ceilings, providers)

    def save(
        self, caller: AdminCaller, settings: SandboxSettings, credentials: Mapping[str, str] | None
    ) -> SandboxView:
        """Choose a provider and limits; `credentials` None keeps what is stored for it.

        Raises `UnknownSandboxProviderError`, `InvalidSandboxSettingsError`, `InvalidCredentialsInputError`, or
        `CredentialsNotConfiguredError` when the provider needs credentials and has none.
        """
        sandbox = self.catalog.get(settings.provider)
        self._check(sandbox.manifest, settings)
        stored = self._load(caller.workspace_id, settings.provider)
        schema = sandbox.manifest.credential_schema
        if schema and credentials is not None:
            values = merge_and_validate(schema, credentials, stored)
            context = _context(caller.workspace_id, settings.provider)
            encrypted = self.cipher.encrypt(json.dumps(values), context)
            self.credentials.save(caller.workspace_id, _key(settings.provider), encrypted)
        elif schema and stored is None:
            raise CredentialsNotConfiguredError
        self.store.save(caller.workspace_id, settings)
        return self.view(caller)

    def check(self, caller: AdminCaller, provider: str, submitted: Mapping[str, str] | None) -> ConnectionCheck:
        """Run a tiny program with unsaved values, or the stored ones when `submitted` is None.

        Raises as `save` does for the provider and its credentials.
        """
        sandbox = self.catalog.get(provider)
        schema = sandbox.manifest.credential_schema
        stored = self._load(caller.workspace_id, provider)
        if submitted is not None:
            return sandbox.check_connection(merge_and_validate(schema, submitted, stored))
        if schema and stored is None:
            raise CredentialsNotConfiguredError
        return sandbox.check_connection(stored or {})

    def run(self, workspace_id: WorkspaceId, code: str) -> RunResult:
        """Run `code` in the workspace's sandbox, starting clean. Never raises for expected failures."""
        settings = self._settings(workspace_id)
        if len(code) > MAX_CODE_CHARS:
            return RunResult(stderr="The program is too long.", error_code=SandboxErrorCode.ERROR)
        sandbox = self.catalog.get(settings.provider)
        credentials = self._load(workspace_id, settings.provider)
        if sandbox.manifest.credential_schema and credentials is None:
            return RunResult(error_code=SandboxErrorCode.UNAVAILABLE)
        return sandbox.run(SandboxRun(code, settings.limits, credentials or {}, settings.internet_access))

    def model_note(self, workspace_id: WorkspaceId) -> str:
        """What a model must know to write code for the workspace's sandbox; empty when it is not installed."""
        try:
            return self.catalog.get(self._settings(workspace_id).provider).manifest.model_note
        except UnknownSandboxProviderError:
            return ""

    # ---------- helpers ----------

    def _settings(self, workspace_id: WorkspaceId) -> SandboxSettings:
        settings = self.store.get(workspace_id) or SandboxSettings()
        limits, ceilings = settings.limits, self.ceilings
        capped = SandboxLimits(
            timeout_seconds=min(limits.timeout_seconds, ceilings.timeout_seconds),
            memory_mb=min(limits.memory_mb, ceilings.memory_mb),
            output_chars=min(limits.output_chars, ceilings.output_chars),
        )
        return SandboxSettings(settings.provider, capped, settings.internet_access)

    def _check(self, manifest: SandboxManifest, settings: SandboxSettings) -> None:
        limits, ceilings = settings.limits, self.ceilings
        for label, value, ceiling in (
            ("time limit", limits.timeout_seconds, ceilings.timeout_seconds),
            ("memory limit", limits.memory_mb, ceilings.memory_mb),
            ("output limit", limits.output_chars, ceilings.output_chars),
        ):
            if not 1 <= value <= ceiling:
                raise InvalidSandboxSettingsError(f"The {label} must be between 1 and {ceiling}.")
        if settings.internet_access and not manifest.supports_internet:
            raise InvalidSandboxSettingsError(f"{manifest.label} never has internet access.")

    def _provider_view(self, workspace_id: WorkspaceId, sandbox: CodeSandbox) -> SandboxProviderView:
        manifest = sandbox.manifest
        stored = self._load(workspace_id, manifest.name)
        return SandboxProviderView(
            manifest=manifest,
            configured=not manifest.credential_schema or stored is not None,
            credentials=mask_values(manifest.credential_schema, stored or {}),
        )

    def _load(self, workspace_id: WorkspaceId, provider: str) -> CredentialValues | None:
        encrypted = self.credentials.get(workspace_id, _key(provider))
        if encrypted is None:
            return None
        decoded = json.loads(self.cipher.decrypt(encrypted, _context(workspace_id, provider)))
        return {str(k): str(v) for k, v in decoded.items()}


def _key(provider: str) -> str:
    """Sandbox credentials share the tool credentials table under a name no tool plugin can have."""
    return f"code_sandbox.{provider}"


def _context(workspace_id: WorkspaceId, provider: str) -> str:
    return f"code-sandbox-credentials:{workspace_id}:{provider}"
