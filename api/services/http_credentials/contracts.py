"""Records, ports, and errors of saved HTTP credentials.

Invariants:
- Values are stored encrypted, bound to the workspace and credential, and returned to an admin only masked.
- A credential names the hosts it may be sent to; whoever sends it checks every request against them.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import NewType, Protocol
from uuid import UUID

from enums.http_credentials import HttpCredentialKind
from libs.caller import WorkspaceId
from services.providers.contracts import CredentialValues

HttpCredentialId = NewType("HttpCredentialId", UUID)


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class HttpCredentialRecord:
    id: HttpCredentialId
    name: str
    kind: HttpCredentialKind
    allowed_hosts: tuple[str, ...]
    encrypted_values: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class NewHttpCredential:
    id: HttpCredentialId
    name: str
    kind: HttpCredentialKind
    allowed_hosts: tuple[str, ...]
    encrypted_values: str


@dataclass(frozen=True, slots=True)
class HttpCredentialChange:
    name: str
    allowed_hosts: tuple[str, ...]
    encrypted_values: str


@dataclass(frozen=True, slots=True)
class WorkflowUse:
    """A workflow whose draft or published version names the credential."""

    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class HttpCredentialView:
    record: HttpCredentialRecord
    values: Mapping[str, str]
    """Secret values masked; send a masked value back to keep it."""
    used_by: tuple[WorkflowUse, ...]
    signed_in: bool | None = None
    """For a credential that signs in with a browser; None for every other kind."""


@dataclass(frozen=True, slots=True)
class HttpAuth:
    """A decrypted credential on its way into a request. Never store, log, or return it."""

    kind: HttpCredentialKind
    allowed_hosts: tuple[str, ...]
    values: CredentialValues = field(repr=False)
    key: str = ""
    """Names this saved state of the credential, for what is kept outside it (a token). Saving it changes the key."""


# ---------- errors ----------


class HttpCredentialsError(Exception):
    """Base error of the slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class HttpCredentialNotFoundError(HttpCredentialsError):
    message = "This credential does not exist."


class HttpCredentialNameTakenError(HttpCredentialsError):
    message = "A credential with this name already exists."


class HttpCredentialLimitError(HttpCredentialsError):
    message = "This workspace has reached the maximum number of credentials."


class InvalidHttpCredentialError(HttpCredentialsError):
    message = "The credential's settings are not valid."


class HttpCredentialSecretNeededError(HttpCredentialsError):
    message = "Enter the secret again to allow another host."


class HttpCredentialInUseError(HttpCredentialsError):
    def __init__(self, used_by: tuple[WorkflowUse, ...]) -> None:
        names = ", ".join(use.name for use in used_by)
        super().__init__(f"This credential is in use by {names}. Stop using it there first.")
        self.used_by = used_by


class SignInAddressMissingError(HttpCredentialsError):
    message = "Signing in needs the public address of this server (PUBLIC_URL)."


class HttpSignInError(HttpCredentialsError):
    message = "The sign-in did not succeed."


class HttpSignInExpiredError(HttpSignInError):
    message = "This sign-in is no longer valid. Start it again."


# ---------- ports ----------


class HttpCredentialStore(Protocol):
    """Every operation is scoped by `workspace_id`; ids of another workspace behave as missing."""

    def list(self, workspace_id: WorkspaceId) -> list[HttpCredentialRecord]: ...

    def get(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> HttpCredentialRecord:
        """Raises `HttpCredentialNotFoundError`."""
        ...

    def create(
        self, workspace_id: WorkspaceId, new: NewHttpCredential, *, max_per_workspace: int
    ) -> HttpCredentialRecord:
        """Raises `HttpCredentialNameTakenError` (a unique constraint) or `HttpCredentialLimitError` (counted in
        the same transaction; a race may pass it by one)."""
        ...

    def update(
        self, workspace_id: WorkspaceId, credential_id: HttpCredentialId, change: HttpCredentialChange
    ) -> HttpCredentialRecord:
        """Raises `HttpCredentialNotFoundError` or `HttpCredentialNameTakenError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> None: ...

    def uses(self, workspace_id: WorkspaceId) -> Mapping[HttpCredentialId, tuple[WorkflowUse, ...]]:
        """The workflows using each credential; credentials nothing uses are left out."""
        ...


class HttpCredentialReader(Protocol):
    """How a workflow run gets a credential."""

    def auth(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> HttpAuth:
        """Raises `HttpCredentialNotFoundError`."""
        ...
