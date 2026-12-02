"""Workspace members: the owner adds and removes admins."""

from dataclasses import dataclass

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller
from services.accounts.contracts import (
    AccountStore,
    ForbiddenError,
    MemberRecord,
    NewAccount,
    PasswordHasher,
    normalize_email,
)


@dataclass(frozen=True, slots=True)
class NewAdminInput:
    email: str
    name: str
    password: str


@dataclass(frozen=True, slots=True)
class MemberService:
    """Invariant: only the owner changes membership, and the owner can never be removed."""

    accounts: AccountStore
    hasher: PasswordHasher

    def list(self, caller: AdminCaller) -> list[MemberRecord]:
        return self.accounts.list_members(caller.workspace_id)

    def add_admin(self, caller: AdminCaller, data: NewAdminInput) -> MemberRecord:
        """Raises `ForbiddenError` unless the caller is the owner, and `EmailTakenError` for a used email."""
        self._require_owner(caller)
        account = NewAccount(
            email=normalize_email(data.email),
            name=data.name.strip(),
            password_hash=self.hasher.hash(data.password),
        )
        return self.accounts.add_member(caller.workspace_id, account, WorkspaceRole.ADMIN)

    def remove_admin(self, caller: AdminCaller, account_id: AccountId) -> None:
        """Raises `ForbiddenError` unless the caller is the owner; `MemberNotFoundError` if no such admin exists."""
        self._require_owner(caller)
        if account_id == caller.account_id:
            raise ForbiddenError
        self.accounts.remove_member(caller.workspace_id, account_id)

    @staticmethod
    def _require_owner(caller: AdminCaller) -> None:
        if not caller.is_owner:
            raise ForbiddenError
