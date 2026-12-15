"""Admin use cases: attach tools to an app and decide who may use them (spec P3-06, items 1-6, 10, and 11)."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from uuid import UUID

from domain.tools.policy import RoleMode, condition_problems
from enums.audit import AuditAction, AuditActor
from enums.deployments import DeploymentKind
from enums.tool_policy import ToolApprover, ToolMode
from enums.tools import ToolSource
from libs.caller import AdminCaller, AppId, RoleId, WorkspaceId
from services.admin_tools.contracts import AdminChannels
from services.audit.contracts import AuditLog, NewAuditEvent
from services.chat.contracts import ApprovalTerms
from services.providers.contracts import CredentialCipher, InvalidCredentialsInputError
from services.providers.credentials import mask_values, merge_and_validate
from services.readiness.contracts import ToolState
from services.tool_policy.contracts import (
    UNSET,
    AdminToolConsoleOnlyError,
    AppRoleInfo,
    AppToolsView,
    AttachedTool,
    AttachedToolView,
    AttachmentId,
    AttachmentInput,
    AvailableTool,
    EndUserApprovalNeedsIdentityError,
    InvalidConditionError,
    InvalidToolPolicyError,
    PolicyLimits,
    ToolNotAttachedError,
    ToolNotAvailableError,
    ToolPolicyStore,
    ToolUse,
    UnavailableReason,
)
from services.tools.app_tools import AppToolStore
from services.tools.contracts import InvalidToolSettingsError, ToolDefinition
from services.tools.service import ToolService

NESTED_APPROVAL = "nested_approval_refused"
"""The attached app has tools that need approval for the role it runs as; those calls will be refused."""
MIN_APPROVAL_TIMEOUT = 60
"""Expiry is checked once a minute, so less would mean nothing."""
CHANGEABLE = frozenset({ToolSource.OPENAPI, ToolSource.HTTP})
CHANNEL_NAMES = {
    DeploymentKind.WIDGET: "the website widget",
    DeploymentKind.STANDALONE: "the chat page",
    DeploymentKind.API: "the server API",
    DeploymentKind.APP_TOOL: "its use as a tool by other apps",
}
"""Sources whose tools can change after attaching without a review of their own."""


@dataclass(frozen=True, slots=True)
class ToolPolicyService:
    """Every admin (owner or admin) may attach tools and set policies.

    Invariants:
    - Only an available tool can be attached, and modes exist only for roles of the app.
    - Saved settings satisfy the tool's schema, are stored encrypted, and are only returned masked.
    - A saved condition names arguments the tool has, with operators that fit their types.
    """

    store: ToolPolicyStore
    tools: ToolService
    app_tools: AppToolStore
    cipher: CredentialCipher
    audit: AuditLog
    new_id: Callable[[], UUID]
    limits: PolicyLimits = PolicyLimits()
    channels: AdminChannels | None = None
    """For keeping admin tools on admin-only apps; None refuses every admin tool."""

    def overview(self, caller: AdminCaller, app_id: AppId) -> AppToolsView:
        """Raises `AppNotFoundError`."""
        workspace_id = caller.workspace_id
        self.store.roles(workspace_id, app_id)
        saved = self.store.max_tool_calls(workspace_id, app_id)
        ceiling = self.limits.max_tool_calls
        return AppToolsView(
            tools=self.states(workspace_id, app_id),
            max_tool_calls=ceiling if saved is None else min(saved, ceiling),
            limits=self.limits,
        )

    def uses(self, caller: AdminCaller) -> tuple[ToolUse, ...]:
        """Which apps use which tools, so an admin knows what deleting one takes away."""
        return self.store.uses(caller.workspace_id)

    def available(self, caller: AdminCaller, app_id: AppId) -> list[AvailableTool]:
        """Every tool of the workspace, with the modes suggested for this app's roles. Raises `AppNotFoundError`."""
        workspace_id = caller.workspace_id
        roles = self.store.roles(workspace_id, app_id)
        attached = {a.tool for a in self.store.list(workspace_id, app_id)}
        unconfigured = self.tools.unconfigured_plugins(workspace_id)
        return [
            AvailableTool(
                definition=d,
                attached=d.name in attached,
                unavailable="missing_credentials" if d.plugin in unconfigured else None,
                suggested_modes=suggested_modes(d, roles),
            )
            for d in self.tools.definitions(workspace_id)
        ]

    def attach(self, caller: AdminCaller, app_id: AppId, tool: str, data: AttachmentInput) -> AttachedToolView:
        """Attach with the suggested modes, overridden by those in `data`.

        Raises `AppNotFoundError`, `ToolNotAvailableError`, `ToolAlreadyAttachedError`, `AppToolLimitError`, and
        the errors of `edit`.
        """
        workspace_id = caller.workspace_id
        roles = self.store.roles(workspace_id, app_id)
        definition = self._definitions(workspace_id).get(tool)
        if definition is None:
            raise ToolNotAvailableError
        if definition.admin is not None:
            self._admin_only(workspace_id, app_id)
        fresh = AttachedTool(
            id=AttachmentId(self.new_id()),
            workspace_id=workspace_id,
            app_id=app_id,
            tool=tool,
            source=definition.source,
            source_id=definition.plugin,
            fingerprint=definition.fingerprint,
            modes=suggested_modes(definition, roles),
        )
        settings = {} if data.settings is UNSET else data.settings
        attached = self._edited(fresh, replace(data, settings=settings), definition, roles)
        self.store.create(attached, self.limits.max_tools_per_app)
        self._record(caller, AuditAction.TOOL_ATTACHED, attached, data)
        return self._view(attached)

    def edit(self, caller: AdminCaller, app_id: AppId, tool: str, data: AttachmentInput) -> AttachedToolView:
        """Change the sent fields. Saving also accepts the tool's current definition, which clears `changed`.

        Raises `AppNotFoundError`, `ToolNotAttachedError`, `InvalidToolSettingsError`, `InvalidConditionError`,
        `InvalidToolPolicyError`, or `EndUserApprovalNeedsIdentityError`. While the tool is not available, its
        settings and conditions cannot change (`ToolNotAvailableError`).
        """
        roles = self.store.roles(caller.workspace_id, app_id)
        current = self.store.get(caller.workspace_id, app_id, tool)
        definition = current_definition(current, self._definitions(caller.workspace_id))
        attached = self._edited(current, data, definition, roles)
        if definition is not None:
            attached = replace(attached, fingerprint=definition.fingerprint)
        self.store.save(attached)
        self._record(caller, AuditAction.TOOL_POLICY_CHANGED, attached, data)
        return self._view(attached)

    def detach(self, caller: AdminCaller, app_id: AppId, tool: str) -> None:
        """A running answer keeps the tool until it ends. A call that waits for approval is then refused."""
        try:
            attached = self.store.get(caller.workspace_id, app_id, tool)
        except ToolNotAttachedError:
            return
        self.store.delete(caller.workspace_id, app_id, tool)
        self._record(caller, AuditAction.TOOL_DETACHED, attached, AttachmentInput())

    def set_max_tool_calls(self, caller: AdminCaller, app_id: AppId, value: int | None) -> AppToolsView:
        """None goes back to the operator's ceiling. Raises `AppNotFoundError` or `InvalidToolPolicyError`."""
        self.store.roles(caller.workspace_id, app_id)
        if value is not None and not 0 <= value <= self.limits.max_tool_calls:
            raise InvalidToolPolicyError(f"Tool calls per run must be between 0 and {self.limits.max_tool_calls}.")
        self.store.set_max_tool_calls(caller.workspace_id, app_id, value)
        return self.overview(caller, app_id)

    def states(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AttachedToolView, ...]:
        """Every attached tool and whether it can run; also what the readiness list is built from."""
        attachments = self.store.list(workspace_id, app_id)
        if not attachments:
            return ()
        definitions = self._definitions(workspace_id)
        unconfigured = self.tools.unconfigured_plugins(workspace_id)
        return tuple(self._view(a, definitions, unconfigured) for a in attachments)

    def settings_of(self, attached: AttachedTool) -> dict[str, str]:
        """Decrypted settings for running the tool; never return them to a client."""
        if attached.encrypted_settings is None:
            return {}
        decoded = json.loads(self.cipher.decrypt(attached.encrypted_settings, _context(attached)))
        return {str(k): str(v) for k, v in decoded.items()}

    # ---------- helpers ----------

    def _admin_only(self, workspace_id: WorkspaceId, app_id: AppId) -> None:
        """Raises `AdminToolConsoleOnlyError` while another channel reaches the app. A channel opened at the same
        moment is still kept from admin tools: runs check their channel too."""
        if self.channels is None:
            raise AdminToolConsoleOnlyError(["every channel"])
        opened = self.channels.open_channels(workspace_id, app_id)
        if opened:
            raise AdminToolConsoleOnlyError([CHANNEL_NAMES.get(kind, kind.value) for kind in opened])

    def _record(self, caller: AdminCaller, action: AuditAction, attached: AttachedTool, data: AttachmentInput) -> None:
        """Names the changed fields. Setting values stay out of the log: they may be secrets."""
        changed = [f.name for f in fields(data) if getattr(data, f.name) is not UNSET]
        details = {
            "changed": changed,
            "enabled": attached.enabled,
            "approver": attached.approver.value,
            "modes": {str(role): mode.mode.value for role, mode in attached.modes.items()},
        }
        self.audit.record(
            NewAuditEvent(
                workspace_id=caller.workspace_id,
                actor=AuditActor.ACCOUNT,
                actor_id=str(caller.account_id),
                action=action,
                app_id=attached.app_id,
                tool=attached.tool,
                details=details,
            )
        )

    def _definitions(self, workspace_id: WorkspaceId) -> dict[str, ToolDefinition]:
        return {d.name: d for d in self.tools.definitions(workspace_id)}

    def _edited(
        self,
        current: AttachedTool,
        data: AttachmentInput,
        definition: ToolDefinition | None,
        roles: tuple[AppRoleInfo, ...],
    ) -> AttachedTool:
        edited = replace(
            current,
            enabled=current.enabled if data.enabled is UNSET else data.enabled,
            approver=current.approver if data.approver is UNSET else data.approver,
            display_label=current.display_label if data.display_label is UNSET else _label(data.display_label),
            timeout_seconds=self._timeout(current, data),
            calls_per_minute=self._calls(current, data),
            approval_timeout_seconds=self._approval_timeout(current, data),
            on_approval_timeout=(
                current.on_approval_timeout if data.on_approval_timeout is UNSET else data.on_approval_timeout
            ),
            modes=_modes(current, data, definition, roles),
        )
        if data.settings is not UNSET:
            edited = replace(edited, encrypted_settings=self._settings(current, data.settings, definition))
        confirming = {r for r, m in edited.modes.items() if m.mode is ToolMode.APPROVAL}
        if edited.approver is ToolApprover.END_USER and any(r.anonymous and r.id in confirming for r in roles):
            raise EndUserApprovalNeedsIdentityError
        return edited

    def _settings(
        self, current: AttachedTool, submitted: Mapping[str, str], definition: ToolDefinition | None
    ) -> str | None:
        if definition is None:
            raise ToolNotAvailableError
        schema = self.tools.settings_schema(current.tool)
        if unknown := set(submitted) - {f.name for f in schema}:
            raise InvalidToolSettingsError(f"This tool has no setting {', '.join(sorted(unknown))}.")
        if not schema:
            return None
        try:
            values = merge_and_validate(schema, submitted, self.settings_of(current))
        except InvalidCredentialsInputError as error:
            raise InvalidToolSettingsError(error.message) from error
        return self.cipher.encrypt(json.dumps(values), _context(current))

    def _timeout(self, current: AttachedTool, data: AttachmentInput) -> int | None:
        if data.timeout_seconds is UNSET:
            return current.timeout_seconds
        ceiling = timeout_ceiling(current.source, self.limits)
        if data.timeout_seconds is not None and not 1 <= data.timeout_seconds <= ceiling:
            raise InvalidToolPolicyError(f"The timeout must be between 1 and {ceiling} seconds.")
        return data.timeout_seconds

    def _approval_timeout(self, current: AttachedTool, data: AttachmentInput) -> int | None:
        value, ceiling = data.approval_timeout_seconds, self.limits.max_approval_timeout_seconds
        if value is UNSET:
            return current.approval_timeout_seconds
        if value is not None and not MIN_APPROVAL_TIMEOUT <= value <= ceiling:
            raise InvalidToolPolicyError(
                f"The time to approve must be between {MIN_APPROVAL_TIMEOUT} and {ceiling} seconds."
            )
        return value

    def _calls(self, current: AttachedTool, data: AttachmentInput) -> int | None:
        value, ceiling = data.calls_per_minute, self.limits.calls_per_minute
        if value is UNSET:
            return current.calls_per_minute
        if value is not None and (value < 1 or (ceiling and value > ceiling)):
            allowed = f"between 1 and {ceiling}" if ceiling else "at least 1"
            raise InvalidToolPolicyError(f"Calls per minute must be {allowed}.")
        return value

    def _view(
        self,
        attached: AttachedTool,
        definitions: Mapping[str, ToolDefinition] | None = None,
        unconfigured: frozenset[str] | None = None,
    ) -> AttachedToolView:
        known = self._definitions(attached.workspace_id) if definitions is None else definitions
        missing = self.tools.unconfigured_plugins(attached.workspace_id) if unconfigured is None else unconfigured
        definition = current_definition(attached, known)
        return AttachedToolView(
            attached=attached,
            settings=mask_values(self.tools.settings_schema(attached.tool), self.settings_of(attached)),
            definition=definition,
            unavailable=unavailable_reason(attached, definition, missing),
            changed=definition is not None
            and attached.source in CHANGEABLE
            and definition.fingerprint != attached.fingerprint,
            warnings=self._warnings(attached),
        )

    def _warnings(self, attached: AttachedTool) -> tuple[str, ...]:
        if attached.source is not ToolSource.APP:
            return ()
        called = next((t for t in self.app_tools.list(attached.workspace_id) if str(t.id) == attached.source_id), None)
        if called is None:
            return ()
        blocked = RoleMode(ToolMode.BLOCKED)
        modes = (
            a.modes.get(called.run_as_role_id, blocked)
            for a in self.store.list(attached.workspace_id, called.app_id)
            if a.enabled
        )
        return (NESTED_APPROVAL,) if any(m.mode is ToolMode.APPROVAL for m in modes) else ()


def current_definition(attached: AttachedTool, definitions: Mapping[str, ToolDefinition]) -> ToolDefinition | None:
    """The definition the attachment means, or None when it is gone or its name now belongs to something else."""
    definition = definitions.get(attached.tool)
    if definition is None or (definition.source, definition.plugin) != (attached.source, attached.source_id):
        return None
    return definition


def unavailable_reason(
    attached: AttachedTool, definition: ToolDefinition | None, unconfigured: frozenset[str]
) -> UnavailableReason | None:
    if definition is None:
        return "not_approved" if attached.source is ToolSource.MCP else "removed"
    return "missing_credentials" if definition.plugin in unconfigured else None


def suggested_modes(definition: ToolDefinition, roles: tuple[AppRoleInfo, ...]) -> dict[RoleId, RoleMode]:
    """From the tool's untrusted hints; only a starting point for the admin (item 5)."""
    harmless = definition.source is ToolSource.APP or (definition.hints.read_only and not definition.hints.destructive)
    signed_in = RoleMode(ToolMode.ALLOW if harmless else ToolMode.APPROVAL)
    return {r.id: RoleMode(ToolMode.BLOCKED) if r.anonymous else signed_in for r in roles}


def timeout_ceiling(source: ToolSource, limits: PolicyLimits) -> int:
    return limits.run_timeout_seconds if source is ToolSource.APP else limits.tool_timeout_seconds


def approval_terms(attached: AttachedTool, limits: PolicyLimits) -> ApprovalTerms:
    """Who decides and for how long, with the suggested time where the admin set none, never past the ceiling."""
    by_user = attached.approver is ToolApprover.END_USER
    suggested = limits.end_user_approval_timeout_seconds if by_user else limits.admin_approval_timeout_seconds
    seconds = min(attached.approval_timeout_seconds or suggested, limits.max_approval_timeout_seconds)
    return ApprovalTerms(attached.approver, seconds, attached.on_approval_timeout)


def _modes(
    current: AttachedTool,
    data: AttachmentInput,
    definition: ToolDefinition | None,
    roles: tuple[AppRoleInfo, ...],
) -> Mapping[RoleId, RoleMode]:
    if data.modes is UNSET:
        return current.modes
    if not {r.id for r in roles} >= set(data.modes):
        raise InvalidToolPolicyError("A mode names a role this app does not have.")
    for mode in data.modes.values():
        if mode.condition is None:
            continue
        if mode.mode is not ToolMode.APPROVAL:
            raise InvalidConditionError("A condition only applies to the mode `approval`.")
        if definition is None:
            raise ToolNotAvailableError
        if problems := condition_problems(mode.condition, definition.parameters):
            raise InvalidConditionError(" ".join(problems))
    return {**current.modes, **data.modes}


def _label(text: str | None) -> str | None:
    return (text or "").strip() or None


def _context(attached: AttachedTool) -> str:
    return f"app-tool-settings:{attached.workspace_id}:{attached.id}"


@dataclass(frozen=True, slots=True)
class AppToolStates:
    """`ToolStates` for the readiness list: the app's enabled tools."""

    policies: ToolPolicyService

    @property
    def warn_above(self) -> int:
        return self.policies.limits.warn_above_tools

    def of_app(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[ToolState, ...]:
        return tuple(
            ToolState(
                name=view.attached.tool,
                usable=view.unavailable is None,
                blocked_for_all=all(m.mode is ToolMode.BLOCKED for m in view.attached.modes.values()),
                changed=view.changed,
                nested_approval=NESTED_APPROVAL in view.warnings,
            )
            for view in self.policies.states(workspace_id, app_id)
            if view.attached.enabled
        )
