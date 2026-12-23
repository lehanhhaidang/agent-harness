"""Records, ports, and errors of lent models.

A workspace stores `provider="harness"` and `model=<alias>`. Which key and real model stand behind an alias is
looked up at every call, so the system admin can change them without touching an agent, and the workspace never
learns them.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import NewType, Protocol
from uuid import UUID

from enums.providers import ManagedModelKind, ManagedModelUseKind, ProviderErrorKind
from libs.caller import WorkspaceId
from services.providers.contracts import MANAGED_PROVIDER, ModelNotAvailableError

SystemCredentialId = NewType("SystemCredentialId", UUID)
ManagedModelId = NewType("ManagedModelId", UUID)


@dataclass(frozen=True, slots=True)
class SystemCredentialRecord:
    id: SystemCredentialId
    provider: str
    label: str
    encrypted_values: str
    models: int = 0
    """How many lent models use it."""


@dataclass(frozen=True, slots=True)
class ManagedModelRecord:
    id: ManagedModelId
    alias: str
    kind: ManagedModelKind
    credential_id: SystemCredentialId
    credential_label: str
    provider: str
    upstream_model: str


@dataclass(frozen=True, slots=True)
class ModelUpstream:
    credential_id: SystemCredentialId
    model: str


@dataclass(frozen=True, slots=True)
class NewManagedModel:
    alias: str
    kind: ManagedModelKind
    upstream: ModelUpstream


@dataclass(frozen=True, slots=True)
class ManagedModelUse:
    kind: ManagedModelUseKind
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class ModelTokens:
    alias: str
    provider: str
    upstream_model: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class MonthlyTokens:
    used: int
    limit: int | None


@dataclass(frozen=True, slots=True)
class ManagedCall:
    """One permitted call to the real model behind an alias. `credentials` must never reach a client."""

    workspace_id: WorkspaceId
    alias: str
    provider: str
    model: str
    credentials: Mapping[str, str]


# ---------- errors ----------


class ManagedModelRefusedError(Exception):
    """The call may not be made: the alias is gone, or the month's tokens are used up."""

    def __init__(self, kind: ProviderErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


# ---------- ports ----------


class ManagedModelNames(Protocol):
    def names(self, workspace_id: WorkspaceId, kind: ManagedModelKind) -> tuple[str, ...]:
        """The aliases of this kind lent to the workspace, by name. Empty: the provider does not exist for it."""
        ...

    def upstream(self, workspace_id: WorkspaceId, alias: str) -> tuple[str, str] | None:
        """The real provider and model behind an alias. Never show them to the workspace."""
        ...


class ManagedModelGate(Protocol):
    """What the provider plugins call through."""

    def open(self, workspace_id: WorkspaceId, kind: ManagedModelKind, alias: str) -> ManagedCall:
        """Raises `ManagedModelRefusedError` when the alias is not lent to the workspace."""
        ...

    def require_tokens(self, workspace_id: WorkspaceId) -> None:
        """Raises `ManagedModelRefusedError` when the month's tokens are used up. The last call may pass the limit."""
        ...

    def record(self, call: ManagedCall, input_tokens: int, output_tokens: int) -> None: ...


class ManagedModelStore(Protocol):
    def models(self, workspace_id: WorkspaceId) -> list[ManagedModelRecord]: ...

    def find(self, workspace_id: WorkspaceId, alias: str) -> tuple[ManagedModelRecord, str] | None:
        """The model and its key's encrypted values."""
        ...

    def tokens(self, workspace_id: WorkspaceId, month: date) -> MonthlyTokens: ...

    def add_tokens(self, call: ManagedCall, month: date, input_tokens: int, output_tokens: int) -> None: ...


class SystemModelStore(ManagedModelStore, Protocol):
    """What only the system admin may do."""

    def credentials(self) -> list[SystemCredentialRecord]: ...

    def credential(self, credential_id: SystemCredentialId) -> SystemCredentialRecord:
        """Raises `SystemCredentialNotFoundError`."""
        ...

    def save_credential(self, record: SystemCredentialRecord) -> None:
        """Insert or replace by id. Raises `NameTakenError` when another key has the label."""
        ...

    def delete_credential(self, credential_id: SystemCredentialId) -> None:
        """Raises `SystemCredentialNotFoundError` or `SystemCredentialInUseError`."""
        ...

    def workspace_name(self, workspace_id: WorkspaceId) -> str | None:
        """None: the workspace does not exist."""
        ...

    def add_model(self, workspace_id: WorkspaceId, model: NewManagedModel) -> None:
        """Raises `NameTakenError` when the workspace already has the alias."""
        ...

    def change_upstream(self, workspace_id: WorkspaceId, model_id: ManagedModelId, upstream: ModelUpstream) -> None: ...

    def remove_model(self, workspace_id: WorkspaceId, model_id: ManagedModelId) -> None: ...

    def uses(self, workspace_id: WorkspaceId, alias: str) -> tuple[ManagedModelUse, ...]:
        """Agents, knowledge bases, and workflows (their draft included) that name the alias."""
        ...

    def usage(self, workspace_id: WorkspaceId, month: date) -> list[ModelTokens]: ...

    def set_token_limit(self, workspace_id: WorkspaceId, monthly_tokens: int | None) -> None: ...


def require_lent(
    names: ManagedModelNames | None,
    workspace_id: WorkspaceId,
    kind: ManagedModelKind,
    choice: tuple[str | None, str | None],
) -> None:
    """Raises `ModelNotAvailableError` when the choice is the harness provider with a model it does not lend."""
    provider, model = choice
    if provider != MANAGED_PROVIDER:
        return
    if names is None or model not in names.names(workspace_id, kind):
        raise ModelNotAvailableError
