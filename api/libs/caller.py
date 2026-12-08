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
RoleId = NewType("RoleId", UUID)
"""An end-user role defined on an app (`app_roles.id`)."""


@dataclass(frozen=True, slots=True)
class AdminCaller:
    """An admin signed in to the Admin UI, with their role in the workspace they act in."""

    account_id: AccountId
    workspace_id: WorkspaceId
    role: WorkspaceRole

    @property
    def is_owner(self) -> bool:
        return self.role is WorkspaceRole.OWNER

    @property
    def administers(self) -> bool:
        """Owners and admins administer the workspace; members only chat."""
        return self.role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


@dataclass(frozen=True, slots=True)
class EndUserCaller:
    """A verified end user admitted to a deployment.

    Invariant: `roles` is non-empty and contains only roles defined on the app, in the order the
    caller's source listed them; `roles[0]` is the role whose prompt and model apply. `role_ids[i]`
    is the ID of `roles[i]`, matched at admission; knowledge access is checked by ID.
    """

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    end_user_id: EndUserId
    roles: tuple[str, ...]
    role_ids: tuple[RoleId, ...]
    attributes: Mapping[str, str] = field(default_factory=dict)
    """Verified claims available to prompt templates as `user.<name>` (for example `user.name`)."""

    @property
    def role(self) -> str:
        return self.roles[0]


@dataclass(frozen=True, slots=True)
class AnonymousCaller:
    """An unauthenticated visitor admitted to a deployment; gets that deployment's anonymous role."""

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    end_user_id: EndUserId
    role: str
    role_id: RoleId

    @property
    def role_ids(self) -> tuple[RoleId, ...]:
        return (self.role_id,)


ChatCaller = EndUserCaller | AnonymousCaller
WidgetCaller = ChatCaller
