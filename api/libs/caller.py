"""Framework-neutral identity of whoever is calling a use case.

The transport layer admits a caller and passes this value first to every use
case. End-user and anonymous variants are added with the widget.
"""

from dataclasses import dataclass
from typing import NewType
from uuid import UUID

from enums.accounts import WorkspaceRole

AccountId = NewType("AccountId", UUID)
WorkspaceId = NewType("WorkspaceId", UUID)


@dataclass(frozen=True, slots=True)
class AdminCaller:
    """An admin signed in to the Admin UI, with their role in the workspace they act in."""

    account_id: AccountId
    workspace_id: WorkspaceId
    role: WorkspaceRole

    @property
    def is_owner(self) -> bool:
        return self.role is WorkspaceRole.OWNER
