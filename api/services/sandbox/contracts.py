"""Records, ports, and errors of the code sandbox slice (spec P3-05).

Invariant: model-written code never runs in the API or worker process. A provider runs it elsewhere, starts
every run clean, and enforces the limits it is given.
"""

from dataclasses import dataclass
from typing import Protocol

from enums.sandbox import SandboxErrorCode
from libs.caller import WorkspaceId
from services.providers.contracts import ConnectionCheck, CredentialValues, FormField
from services.tools.contracts import ToolsError


@dataclass(frozen=True, slots=True)
class SandboxLimits:
    timeout_seconds: int = 10
    memory_mb: int = 256
    output_chars: int = 20_000


@dataclass(frozen=True, slots=True)
class RunResult:
    stdout: str = ""
    stderr: str = ""
    result: str = ""
    """The value of the last expression as text; empty when there is none or it is None."""
    error_code: SandboxErrorCode | None = None
    duration_ms: int = 0


@dataclass(frozen=True, slots=True)
class SandboxManifest:
    name: str
    label: str
    description: str
    credential_schema: tuple[FormField, ...] = ()
    supports_internet: bool = False
    """The admin may give runs internet access."""
    model_note: str = ""
    """What a model must know to write code for this provider, such as missing modules."""
    limits_memory: bool = True
    """False when the provider fixes the memory itself."""


@dataclass(frozen=True, slots=True)
class SandboxRun:
    code: str
    limits: SandboxLimits
    credentials: CredentialValues
    internet_access: bool = False


@dataclass(frozen=True, slots=True)
class SandboxSettings:
    """A workspace's choice."""

    provider: str = "monty"
    limits: SandboxLimits = SandboxLimits()
    internet_access: bool = False


class UnknownSandboxProviderError(ToolsError):
    message = "This code sandbox is not installed."


class InvalidSandboxSettingsError(ToolsError):
    message = "The code sandbox settings are not valid."


class CodeSandbox(Protocol):
    """A `code_sandbox` plugin."""

    @property
    def manifest(self) -> SandboxManifest: ...

    def run(self, run: SandboxRun) -> RunResult:
        """Never raises for what the code does or for an unreachable provider: see `RunResult.error_code`."""
        ...

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        """Run `print(1 + 1)`. Never raises for provider failures."""
        ...


class CodeSandboxCatalog(Protocol):
    def all(self) -> list[CodeSandbox]: ...

    def get(self, name: str) -> CodeSandbox:
        """Raises `UnknownSandboxProviderError`."""
        ...


class SandboxSettingsStore(Protocol):
    def get(self, workspace_id: WorkspaceId) -> SandboxSettings | None:
        """None until an admin saved a choice."""
        ...

    def save(self, workspace_id: WorkspaceId, settings: SandboxSettings) -> None: ...
