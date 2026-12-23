"""The signed-in account's own name and the name of its workspace (spec P6-10)."""

from dataclasses import dataclass

from libs.caller import AdminCaller
from services.accounts.contracts import AccountStore, ForbiddenError, InvalidSessionError, LoginCandidate


@dataclass(frozen=True, slots=True)
class ProfileService:
    accounts: AccountStore

    def get(self, caller: AdminCaller) -> LoginCandidate:
        member = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if member is None:
            raise InvalidSessionError
        return member

    def rename(self, caller: AdminCaller, name: str) -> LoginCandidate:
        self.accounts.rename_account(caller.account_id, name)
        return self.get(caller)

    def rename_workspace(self, caller: AdminCaller, name: str) -> LoginCandidate:
        """Raises `ForbiddenError` for a `member`."""
        if not caller.administers:
            raise ForbiddenError
        self.accounts.rename_workspace(caller.workspace_id, name)
        return self.get(caller)
