"""Workspace members.

The owner adds and removes admins; the owner and admins add and remove members (spec P2-07).
"""

from dataclasses import dataclass

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller
from services.accounts.contracts import (
    AccountStore,
    ForbiddenError,
    MemberNotFoundError,
    MemberRecord,
    NewAccount,
    PasswordHasher,
    normalize_email,
)

ADDABLE_ROLES = (WorkspaceRole.ADMIN, WorkspaceRole.MEMBER)


@dataclass(frozen=True, slots=True)
class NewMemberInput:
    email: str
    name: str
    password: str
    role: WorkspaceRole = WorkspaceRole.ADMIN


@dataclass(frozen=True, slots=True)
class MemberService:
    """Invariants: only the owner manages admins; owners and admins manage members; the owner is never removed."""

    accounts: AccountStore
    hasher: PasswordHasher

    def list(self, caller: AdminCaller) -> list[MemberRecord]:
        return self.accounts.list_members(caller.workspace_id)

    def add(self, caller: AdminCaller, data: NewMemberInput) -> MemberRecord:
        """Raises `ForbiddenError` when the caller may not add this role, and `EmailTakenError` for a used email."""
        if data.role not in ADDABLE_ROLES or not may_manage(caller, data.role):
            raise ForbiddenError
        account = NewAccount(
            email=normalize_email(data.email),
            name=data.name.strip(),
            password_hash=self.hasher.hash(data.password),
        )
        return self.accounts.add_member(caller.workspace_id, account, data.role)

    def remove(self, caller: AdminCaller, account_id: AccountId) -> None:
        """Raises `ForbiddenError` when the caller may not remove this account (themselves or the owner included),
        and `MemberNotFoundError` when it is not a member of the workspace."""
        if account_id == caller.account_id:
            raise ForbiddenError
        target = self.accounts.find_membership(account_id, caller.workspace_id)
        if target is None:
            raise MemberNotFoundError
        if not may_manage(caller, target.role):
            raise ForbiddenError
        self.accounts.remove_member(caller.workspace_id, account_id)


def may_manage(caller: AdminCaller, role: WorkspaceRole) -> bool:
    """Whether the caller may add, remove, or reset the password of an account with this role."""
    if role is WorkspaceRole.OWNER:
        return False
    if role is WorkspaceRole.ADMIN:
        return caller.is_owner
    return caller.administers
