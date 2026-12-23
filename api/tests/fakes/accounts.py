"""In-memory fakes of the accounts ports. Honest, small implementations, not mocks."""

from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import uuid4

from enums.accounts import AccountStatus, WorkspaceRole
from libs.caller import AccountId, WorkspaceId
from services.accounts.contracts import (
    AccessClaims,
    AccountRecord,
    EmailTakenError,
    InvalidSessionError,
    LoginCandidate,
    MemberNotFoundError,
    MemberRecord,
    NewAccount,
    SetupAlreadyDoneError,
)

FIXED_NOW = datetime(2026, 1, 1, 12, 0, 0)


class FakeHasher:
    """Reversible "hash" so tests stay fast; records every verify call."""

    def __init__(self) -> None:
        self.verify_calls = 0

    def hash(self, password: str) -> str:
        return f"hashed:{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        self.verify_calls += 1
        return password_hash == f"hashed:{password}"


@dataclass
class _StoredAccount:
    record: AccountRecord
    password_hash: str
    workspace_id: WorkspaceId
    role: WorkspaceRole
    joined_at: datetime = FIXED_NOW
    last_login_at: datetime | None = None
    session_version: int = 0
    is_system_admin: bool = False
    workspace_locked: bool = False


@dataclass
class InMemoryAccounts:
    """Implements both `SetupStore` and `AccountStore`."""

    accounts: dict[AccountId, _StoredAccount] = field(default_factory=dict)
    setup_workspace: WorkspaceId | None = None
    workspace_names: dict[WorkspaceId, str] = field(default_factory=dict)

    def is_setup_done(self) -> bool:
        return self.setup_workspace is not None

    def complete_setup(self, workspace_name: str, owner: NewAccount, completed_at: datetime) -> WorkspaceId:
        if self.setup_workspace is not None:
            raise SetupAlreadyDoneError
        self.setup_workspace = WorkspaceId(uuid4())
        self.workspace_names[self.setup_workspace] = workspace_name
        self._create(self.setup_workspace, owner, WorkspaceRole.OWNER)
        return self.setup_workspace

    def find_login_candidate(self, email: str) -> LoginCandidate | None:
        stored = next((a for a in self.accounts.values() if a.record.email == email), None)
        return self._candidate(stored) if stored else None

    def find_membership(self, account_id: AccountId, workspace_id: WorkspaceId) -> LoginCandidate | None:
        stored = self.accounts.get(account_id)
        if stored is None or stored.workspace_id != workspace_id:
            return None
        return self._candidate(stored)

    def record_login(self, account_id: AccountId, at: datetime) -> None:
        self.accounts[account_id].last_login_at = at

    def rename_account(self, account_id: AccountId, name: str) -> None:
        self.accounts[account_id].record = replace(self.accounts[account_id].record, name=name)

    def change_password(self, account_id: AccountId, password_hash: str) -> int:
        stored = self.accounts[account_id]
        stored.password_hash = password_hash
        stored.session_version += 1
        return stored.session_version

    def rename_workspace(self, workspace_id: WorkspaceId, name: str) -> None:
        self.workspace_names[workspace_id] = name

    def list_members(self, workspace_id: WorkspaceId) -> list[MemberRecord]:
        return [
            MemberRecord(account=a.record, role=a.role, joined_at=a.joined_at)
            for a in self.accounts.values()
            if a.workspace_id == workspace_id
        ]

    def add_member(self, workspace_id: WorkspaceId, account: NewAccount, role: WorkspaceRole) -> MemberRecord:
        stored = self._create(workspace_id, account, role)
        return MemberRecord(account=stored.record, role=role, joined_at=stored.joined_at)

    def create_workspace(self, name: str, owner: NewAccount) -> WorkspaceId:
        workspace_id = WorkspaceId(uuid4())
        self.workspace_names[workspace_id] = name
        self._create(workspace_id, owner, WorkspaceRole.OWNER)
        return workspace_id

    def remove_member(self, workspace_id: WorkspaceId, account_id: AccountId) -> None:
        stored = self.accounts.get(account_id)
        if stored is None or stored.workspace_id != workspace_id or stored.role is WorkspaceRole.OWNER:
            raise MemberNotFoundError
        del self.accounts[account_id]

    def disable(self, account_id: AccountId) -> None:
        stored = self.accounts[account_id]
        stored.record = AccountRecord(
            id=stored.record.id, email=stored.record.email, name=stored.record.name, status=AccountStatus.DISABLED
        )

    def _create(self, workspace_id: WorkspaceId, account: NewAccount, role: WorkspaceRole) -> _StoredAccount:
        if any(a.record.email == account.email for a in self.accounts.values()):
            raise EmailTakenError
        record = AccountRecord(
            id=AccountId(uuid4()), email=account.email, name=account.name, status=AccountStatus.ACTIVE
        )
        stored = _StoredAccount(
            record=record, password_hash=account.password_hash, workspace_id=workspace_id, role=role
        )
        self.accounts[record.id] = stored
        return stored

    def _candidate(self, stored: _StoredAccount) -> LoginCandidate:
        return LoginCandidate(
            account=stored.record,
            password_hash=stored.password_hash,
            workspace_id=stored.workspace_id,
            workspace_name=self.workspace_names.get(stored.workspace_id, ""),
            role=stored.role,
            session_version=stored.session_version,
            is_system_admin=stored.is_system_admin,
            workspace_locked=stored.workspace_locked,
        )


class FakeAccessTokens:
    def __init__(self) -> None:
        self._issued: dict[str, AccessClaims] = {}

    def issue(self, claims: AccessClaims) -> str:
        token = f"access-{len(self._issued)}"
        self._issued[token] = claims
        return token

    def decode(self, token: str) -> AccessClaims:
        if token not in self._issued:
            raise InvalidSessionError
        return self._issued[token]


class InMemoryRefreshTokens:
    def __init__(self) -> None:
        self.tokens: dict[str, AccessClaims] = {}
        self._counter = 0

    def create(self, claims: AccessClaims) -> str:
        self._counter += 1
        token = f"refresh-{self._counter}"
        self.tokens[token] = claims
        return token

    def consume(self, token: str) -> AccessClaims | None:
        return self.tokens.pop(token, None)

    def revoke(self, token: str) -> None:
        self.tokens.pop(token, None)


class InMemoryLimiter:
    def __init__(self, max_failures: int = 3) -> None:
        self.max_failures = max_failures
        self.failures: dict[str, int] = {}

    def is_locked(self, email: str) -> bool:
        return self.failures.get(email, 0) >= self.max_failures

    def record_failure(self, email: str) -> None:
        self.failures[email] = self.failures.get(email, 0) + 1

    def reset(self, email: str) -> None:
        self.failures.pop(email, None)
