"""Records, ports, and errors of the admin tools slice (spec P4-02).

Invariants:
- An admin tool acts only as the account chatting, rebuilt from the run on every call: the run came through the
  `console` or `playground` deployment, its end user is bound to that account, and the account is an active owner
  or admin of the workspace now. It can do nothing that account could not do on the Admin UI.
- An admin tool never changes the app its own run belongs to.
- No admin tool reads or returns a secret value.
"""

from typing import Protocol
from uuid import UUID

from enums.deployments import DeploymentKind
from libs.caller import AdminCaller, AppId, DeploymentId, WorkspaceId

ADMIN_DEPLOYMENTS = frozenset({DeploymentKind.CONSOLE, DeploymentKind.PLAYGROUND})
"""The only channels whose runs may use admin tools: both are opened by a signed-in admin, as themselves."""
ASK_BEFORE_CHANGING = "ask_before_changing"
"""The attachment setting of a `CHANGE` admin tool; suggested default "true"."""


class AdminCallers(Protocol):
    def admin_of(self, workspace_id: WorkspaceId, run_id: UUID) -> AdminCaller | None:
        """The account chatting in this run, with its current workspace role.

        None when the run did not come through an admin deployment, its end user has no account, or the account
        is not an active owner or admin of the workspace any more.
        """
        ...


class AdminToolUse(Protocol):
    """Whether an app has admin tools attached: such an app must stay reachable from admin channels only."""

    def has_admin_tools(self, workspace_id: WorkspaceId, app_id: AppId) -> bool: ...


class AdminChannels(Protocol):
    """Which channels reach an app, for keeping admin tools in admin channels (spec P4-02, items 5-7)."""

    def open_channels(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[DeploymentKind, ...]:
        """Enabled deployments of the app other than the admin ones, its hidden `app_tool` channel included."""
        ...

    def deployment_kind(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentKind | None: ...


class AdminToolRefusedError(Exception):
    """The call was refused or the use case failed; `message` is safe to show to the model and the admin."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message
