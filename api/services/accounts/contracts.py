"""Records, ports, and errors shared by the accounts use cases."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from enums.accounts import AccountStatus, WorkspaceRole
from libs.caller import AccountId, WorkspaceId

PASSWORD_MIN = 8
PASSWORD_MAX = 128

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class AccountRecord:
    id: AccountId
    email: str
    name: str
    status: AccountStatus


@dataclass(frozen=True, slots=True)
class LoginCandidate:
    """An account with its stored password hash and its membership, as needed to sign in."""

    account: AccountRecord
    password_hash: str
    workspace_id: WorkspaceId
    workspace_name: str
    role: WorkspaceRole
    session_version: int
    is_system_admin: bool
    workspace_locked: bool


@dataclass(frozen=True, slots=True)
class MemberRecord:
    account: AccountRecord
    role: WorkspaceRole
    joined_at: datetime


@dataclass(frozen=True, slots=True)
class NewAccount:
    """A validated account to create. `email` is already normalized; `password_hash` is already hashed."""

    email: str
    name: str
    password_hash: str


@dataclass(frozen=True, slots=True)
class SessionTokens:
    """Tokens issued at sign-in or refresh. The transport layer turns them into cookies."""

    account_id: AccountId
    access_token: str
    refresh_token: str
    access_expires_in: int
    refresh_expires_in: int


@dataclass(frozen=True, slots=True)
class AccessClaims:
    account_id: AccountId
    workspace_id: WorkspaceId
    session_version: int = 0
    """The account's `session_version` when the session began."""


# ---------- errors ----------


class AccountsError(Exception):
    """Base error of the accounts slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."


class SetupAlreadyDoneError(AccountsError):
    message = "Setup has already been completed."


class InitPasswordRequiredError(AccountsError):
    message = "The setup password is missing or wrong."


class InvalidCredentialsError(AccountsError):
    message = "Email or password is incorrect."


class LoginLockedError(AccountsError):
    message = "Too many failed sign-in attempts. Try again later."


class WrongPasswordError(AccountsError):
    message = "The current password is wrong."


class WorkspaceLockedError(AccountsError):
    """Only told to someone who knew the password."""

    message = "This workspace is locked."


class InvalidSessionError(AccountsError):
    message = "Your session has expired. Sign in again."


class ForbiddenError(AccountsError):
    message = "You do not have permission to do this."


class EmailTakenError(AccountsError):
    message = "An account with this email already exists."


class SignUpDisabledError(AccountsError):
    message = "This installation does not accept new sign-ups."


class TooManySignUpsError(AccountsError):
    message = "Too many sign-ups from this address. Try again later."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(self.message)
        self.retry_after_seconds = retry_after_seconds


class MemberNotFoundError(AccountsError):
    message = "This member does not exist in the workspace."


# ---------- ports ----------


class SetupStore(Protocol):
    def is_setup_done(self) -> bool: ...

    def complete_setup(self, workspace_name: str, owner: NewAccount, completed_at: datetime) -> WorkspaceId:
        """Create the workspace, the owner account, the owner membership, and the setup marker in one transaction.

        Raises `SetupAlreadyDoneError` if setup already happened, including when a concurrent
        call won the race (enforced by a unique constraint on the setup marker).
        """
        ...


class AccountStore(Protocol):
    def find_login_candidate(self, email: str) -> LoginCandidate | None:
        """The account with this normalized email and its membership, or None if either is missing."""
        ...

    def find_membership(self, account_id: AccountId, workspace_id: WorkspaceId) -> LoginCandidate | None:
        """None when the account no longer exists or is no longer a member of the workspace."""
        ...

    def record_login(self, account_id: AccountId, at: datetime) -> None: ...

    def rename_account(self, account_id: AccountId, name: str) -> None: ...

    def change_password(self, account_id: AccountId, password_hash: str) -> int:
        """Store the hash and raise `session_version` in one statement. Returns the new version."""
        ...

    def rename_workspace(self, workspace_id: WorkspaceId, name: str) -> None: ...

    def list_members(self, workspace_id: WorkspaceId) -> list[MemberRecord]: ...

    def add_member(self, workspace_id: WorkspaceId, account: NewAccount, role: WorkspaceRole) -> MemberRecord:
        """Create the account and its membership atomically. Raises `EmailTakenError` (unique constraint)."""
        ...

    def create_workspace(self, name: str, owner: NewAccount) -> WorkspaceId:
        """Create a workspace, its owner's account, and the membership atomically. Raises `EmailTakenError`."""
        ...

    def remove_member(self, workspace_id: WorkspaceId, account_id: AccountId) -> None:
        """Delete a non-owner membership and the account. Raises `MemberNotFoundError` when no such admin exists."""
        ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool:
        """True when the password matches. Never raises for a wrong password."""
        ...


class AccessTokenCodec(Protocol):
    def issue(self, claims: AccessClaims) -> str: ...

    def decode(self, token: str) -> AccessClaims:
        """Raises `InvalidSessionError` for an expired, tampered, or malformed token."""
        ...


class RefreshTokenStore(Protocol):
    def create(self, claims: AccessClaims) -> str: ...

    def consume(self, token: str) -> AccessClaims | None:
        """Atomically delete the token and return its claims; None if unknown or already used."""
        ...

    def revoke(self, token: str) -> None: ...


class LoginLimiter(Protocol):
    def is_locked(self, email: str) -> bool: ...

    def record_failure(self, email: str) -> None: ...

    def reset(self, email: str) -> None: ...


def normalize_email(email: str) -> str:
    return email.strip().lower()
