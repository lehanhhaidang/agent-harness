"""Framework-neutral identity of whoever is calling a use case.

The transport layer admits a caller and passes this value first to every use
case. Every variant carries `workspace_id`; chat callers also carry the app
and deployment they were admitted through.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import NewType
from uuid import UUID

from enums.accounts import WorkspaceRole

AccountId = NewType("AccountId", UUID)
WorkspaceId = NewType("WorkspaceId", UUID)
AppId = NewType("AppId", UUID)
DeploymentId = NewType("DeploymentId", UUID)
EndUserId = NewType("EndUserId", UUID)


@dataclass(frozen=True, slots=True)
class AdminCaller:
    """An admin signed in to the Admin UI, with their role in the workspace they act in."""

    account_id: AccountId
    workspace_id: WorkspaceId
    role: WorkspaceRole
    is_system_admin: bool = False
    """Manages the installation, whatever the role in this workspace."""

    @property
    def is_owner(self) -> bool:
        return self.role is WorkspaceRole.OWNER

    @property
    def administers(self) -> bool:
        """Owners and admins administer the workspace; members only chat."""
        return self.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


@dataclass(frozen=True, slots=True)
class EndUserCaller:
    """A verified end user admitted to a deployment."""

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    end_user_id: EndUserId
    attributes: Mapping[str, str] = field(default_factory=dict)
    """Verified claims available to prompt templates as `user.<name>` (for example `user.name`)."""


@dataclass(frozen=True, slots=True)
class AnonymousCaller:
    """An unauthenticated visitor admitted to a deployment."""

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    end_user_id: EndUserId


ChatCaller = EndUserCaller | AnonymousCaller
WidgetCaller = ChatCaller
