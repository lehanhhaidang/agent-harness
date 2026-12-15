"""Records, ports, and errors of the tool policy slice (spec P3-06).

Invariant (the harness's central one, for tools): a run is given only tools an admin attached to its app and
allowed for at least one of the caller's roles; a role nobody decided about gets nothing.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, NewType, Protocol
from uuid import UUID

from domain.tools.policy import RoleMode
from enums.approvals import ApprovalDecision
from enums.tool_policy import ToolApprover
from enums.tools import ToolSource
from libs.caller import AppId, RoleId, WorkspaceId
from services.tools.contracts import ToolDefinition, ToolsError

AttachmentId = NewType("AttachmentId", UUID)

UnavailableReason = Literal["missing_credentials", "not_approved", "removed"]
"""Why an attached tool cannot run: its plugin has no credentials, its MCP tool waits for (another) approval,
or nothing provides it any more."""


class Unset(Enum):
    """Marks a field the admin did not send, where None means "clear it"."""

    UNSET = "unset"


UNSET = Unset.UNSET


@dataclass(frozen=True, slots=True)
class AppRoleInfo:
    id: RoleId
    name: str
    anonymous: bool
    """Some deployment of the app gives this role to visitors who did not sign in."""


@dataclass(frozen=True, slots=True)
class AttachedTool:
    id: AttachmentId
    workspace_id: WorkspaceId
    app_id: AppId
    tool: str
    source: ToolSource
    source_id: str
    """What provided the tool when it was attached (`ToolDefinition.plugin`)."""
    fingerprint: str
    """The definition's hash when an admin last saved this attachment."""
    modes: Mapping[RoleId, RoleMode] = field(default_factory=dict)
    enabled: bool = True
    approver: ToolApprover = ToolApprover.ADMIN
    encrypted_settings: str | None = None
    display_label: str | None = None
    timeout_seconds: int | None = None
    """None uses the tool's own or the suggested timeout."""
    calls_per_minute: int | None = None
    """Per end user; None sets no limit of its own."""
    approval_timeout_seconds: int | None = None
    """None uses the suggested time for the approver."""
    on_approval_timeout: ApprovalDecision = ApprovalDecision.REJECT


@dataclass(frozen=True, slots=True)
class AttachmentInput:
    """What an admin sends when attaching or editing; `UNSET` fields keep their value or take the suggestion."""

    enabled: bool | Unset = UNSET
    settings: Mapping[str, str] | Unset = UNSET
    """Secret values sent back masked keep the stored ones."""
    modes: Mapping[RoleId, RoleMode] | Unset = UNSET
    """Only the roles named here change."""
    approver: ToolApprover | Unset = UNSET
    display_label: str | None | Unset = UNSET
    timeout_seconds: int | None | Unset = UNSET
    calls_per_minute: int | None | Unset = UNSET
    approval_timeout_seconds: int | None | Unset = UNSET
    on_approval_timeout: ApprovalDecision | Unset = UNSET


@dataclass(frozen=True, slots=True)
class PolicyLimits:
    """Operator ceilings."""

    max_tools_per_app: int = 30
    warn_above_tools: int = 20
    tool_timeout_seconds: int = 30
    run_timeout_seconds: int = 300
    """Ceiling for an app called as a tool, which runs a whole chat run."""
    max_tool_calls: int = 10
    calls_per_minute: int = 0
    """0: no ceiling."""
    admin_approval_timeout_seconds: int = 24 * 3600
    """Suggested time for an admin to decide."""
    end_user_approval_timeout_seconds: int = 30 * 60
    """Suggested time for the end user, who is in the chat."""
    max_approval_timeout_seconds: int = 7 * 24 * 3600


@dataclass(frozen=True, slots=True)
class AttachedToolView:
    attached: AttachedTool
    settings: Mapping[str, str]
    """Masked."""
    definition: ToolDefinition | None
    """The tool as it is now; None when it is not available."""
    unavailable: UnavailableReason | None
    changed: bool
    """An imported tool's definition changed since an admin last saved this attachment."""
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AvailableTool:
    definition: ToolDefinition
    attached: bool
    unavailable: UnavailableReason | None
    suggested_modes: Mapping[RoleId, RoleMode]


@dataclass(frozen=True, slots=True)
class AppToolsView:
    tools: tuple[AttachedToolView, ...]
    max_tool_calls: int
    """In force for one run of the app."""
    limits: PolicyLimits


@dataclass(frozen=True, slots=True)
class ToolUse:
    """One app that has a tool attached, enabled or not."""

    tool: str
    source: ToolSource
    source_id: str
    app_id: AppId
    app_name: str


class ToolPolicyStore(Protocol):
    """Every method is scoped to one workspace."""

    def roles(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AppRoleInfo, ...]:
        """Raises `AppNotFoundError`."""
        ...

    def list(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AttachedTool, ...]: ...

    def uses(self, workspace_id: WorkspaceId) -> tuple[ToolUse, ...]: ...

    def get(self, workspace_id: WorkspaceId, app_id: AppId, tool: str) -> AttachedTool:
        """Raises `ToolNotAttachedError`."""
        ...

    def create(self, attached: AttachedTool, max_tools: int) -> None:
        """Raises `ToolAlreadyAttachedError` or `AppToolLimitError`."""
        ...

    def save(self, attached: AttachedTool) -> None:
        """Replace the attachment and its modes. Raises `ToolNotAttachedError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, app_id: AppId, tool: str) -> None: ...

    def max_tool_calls(self, workspace_id: WorkspaceId, app_id: AppId) -> int | None:
        """None when the app sets no limit of its own."""
        ...

    def shows_activity(self, workspace_id: WorkspaceId, app_id: AppId) -> bool:
        """Whether the app's chat shows tool calls to end users."""
        ...

    def set_max_tool_calls(self, workspace_id: WorkspaceId, app_id: AppId, value: int | None) -> None: ...


class ToolNotAvailableError(ToolsError):
    message = "This tool does not exist or is not approved."


class AdminToolConsoleOnlyError(ToolsError):
    """An admin tool attaches only to an app reached from admin channels (spec P4-02, item 5)."""

    def __init__(self, channels: Sequence[str]) -> None:
        super().__init__(
            "Admin tools work only in the Admin UI. Turn off this app's other channels first: "
            + ", ".join(channels)
            + "."
        )


class ToolAlreadyAttachedError(ToolsError):
    message = "This tool is already attached to the app."


class ToolNotAttachedError(ToolsError):
    message = "This tool is not attached to the app."


class AppToolLimitError(ToolsError):
    message = "The app has reached its limit of tools."


class InvalidConditionError(ToolsError):
    message = "The approval condition is not valid."


class InvalidToolPolicyError(ToolsError):
    message = "The tool's policy is not valid."


class EndUserApprovalNeedsIdentityError(ToolsError):
    message = "A role for visitors who did not sign in cannot confirm calls itself. Choose an admin as approver."
