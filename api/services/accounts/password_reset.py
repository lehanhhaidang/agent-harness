"""Giving an account a new password when its owner forgot the old one (spec P6-11)."""

from dataclasses import dataclass

from libs.caller import AccountId, AdminCaller
from services.accounts.contracts import (
    AccountStore,
    ForbiddenError,
    LoginCandidate,
    LoginLimiter,
    MemberNotFoundError,
    PasswordHasher,
    normalize_email,
)
from services.accounts.members import may_manage


@dataclass(frozen=True, slots=True)
class PasswordResetService:
    """Invariant: a reset ends every session of the account and lifts its sign-in lockout."""

    accounts: AccountStore
    hasher: PasswordHasher
    limiter: LoginLimiter

    def for_member(self, caller: AdminCaller, account_id: AccountId, password: str) -> None:
        """Raises `ForbiddenError` for the caller's own account and for one they may not remove, and
        `MemberNotFoundError` when it is not a member of the workspace."""
        if account_id == caller.account_id:
            raise ForbiddenError
        target = self.accounts.find_membership(account_id, caller.workspace_id)
        if target is None:
            raise MemberNotFoundError
        if not may_manage(caller, target.role):
            raise ForbiddenError
        self._reset(target, password)

    def by_operator(self, email: str, password: str) -> None:
        """Reset any account, the owner's included. Only for someone with access to the server.

        Raises `MemberNotFoundError` for an unknown email.
        """
        target = self.accounts.find_login_candidate(normalize_email(email))
        if target is None:
            raise MemberNotFoundError
        self._reset(target, password)

    def _reset(self, target: LoginCandidate, password: str) -> None:
        self.accounts.change_password(target.account.id, self.hasher.hash(password))
        self.limiter.reset(target.account.email)
