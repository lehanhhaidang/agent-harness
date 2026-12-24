"""Admin use cases: attach tools to an app and decide who may use them (spec P3-06, items 1-6, 10, and 11)."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from uuid import UUID

from domain.tools.policy import CallPolicy, condition_problems
from enums.audit import AuditAction, AuditActor
from enums.tool_policy import ToolApprover, ToolMode
from enums.tools import ToolSource
from libs.caller import AdminCaller, AppId, WorkspaceId
from services.audit.contracts import AuditLog, NewAuditEvent
from services.chat.contracts import ApprovalTerms
from services.providers.contracts import CredentialCipher, InvalidCredentialsInputError
from services.providers.credentials import mask_values, merge_and_validate
from services.readiness.contracts import ToolState
from services.tool_policy.contracts import (
    UNSET,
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
"""The attached app has tools that need approval; those calls will be refused."""
MIN_APPROVAL_TIMEOUT = 60
"""Expiry is checked once a minute, so less would mean nothing."""
CHANGEABLE = frozenset({ToolSource.OPENAPI, ToolSource.HTTP, ToolSource.WORKFLOW})
"""Sources whose tools can change after attaching without a review of their own."""


@dataclass(frozen=True, slots=True)
class ToolPolicyService:
    """Every admin (owner or admin) may attach tools and set policies.

    Invariants:
    - Only an available tool can be attached.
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

    def overview(self, caller: AdminCaller, app_id: AppId) -> AppToolsView:
        """Raises `AppNotFoundError`."""
        workspace_id = caller.workspace_id
        self.store.visitors_allowed(workspace_id, app_id)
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
        """Every tool of the workspace an admin may attach, with the suggested policy. Raises `AppNotFoundError`.

        Admin tools are left out: they belong to the Setup Agent, which the platform keeps (spec AC-00, item 17a).
        """
        workspace_id = caller.workspace_id
        self.store.visitors_allowed(workspace_id, app_id)
        attached = {a.tool for a in self.store.list(workspace_id, app_id)}
        unconfigured = self.tools.unconfigured_plugins(workspace_id)
        return [
            AvailableTool(
                definition=d,
                attached=d.name in attached,
                unavailable="missing_credentials" if d.plugin in unconfigured else None,
                suggested_policy=SUGGESTED_POLICY,
            )
            for d in self.tools.definitions(workspace_id)
            if d.admin is None
        ]

    def attach(self, caller: AdminCaller, app_id: AppId, tool: str, data: AttachmentInput) -> AttachedToolView:
        """Attach with the suggested policy, overridden by the one in `data`.

        Admin tools cannot be attached here (spec AC-00, item 17a). Raises `AppNotFoundError`,
        `ToolNotAvailableError`, `ToolAlreadyAttachedError`, `AppToolLimitError`, and the errors of `edit`.
        """
        workspace_id = caller.workspace_id
        visitors = self.store.visitors_allowed(workspace_id, app_id)
        definition = self._definitions(workspace_id).get(tool)
        if definition is None or definition.admin is not None:
            raise ToolNotAvailableError
        fresh = AttachedTool(
            id=AttachmentId(self.new_id()),
            workspace_id=workspace_id,
            app_id=app_id,
            tool=tool,
            source=definition.source,
            source_id=definition.plugin,
            fingerprint=definition.fingerprint,
            policy=SUGGESTED_POLICY,
        )
        settings = {} if data.settings is UNSET else data.settings
        attached = self._edited(fresh, replace(data, settings=settings), definition, visitors=visitors)
        self.store.create(attached, self.limits.max_tools_per_app)
        self._record(caller, AuditAction.TOOL_ATTACHED, attached, data)
        return self._view(attached)

    def edit(self, caller: AdminCaller, app_id: AppId, tool: str, data: AttachmentInput) -> AttachedToolView:
        """Change the sent fields. Saving also accepts the tool's current definition, which clears `changed`.

        Raises `AppNotFoundError`, `ToolNotAttachedError`, `InvalidToolSettingsError`, `InvalidConditionError`,
        `InvalidToolPolicyError`, or `EndUserApprovalNeedsIdentityError`. While the tool is not available, its
        settings and conditions cannot change (`ToolNotAvailableError`).
        """
        visitors = self.store.visitors_allowed(caller.workspace_id, app_id)
        current = self.store.get(caller.workspace_id, app_id, tool)
        definition = current_definition(current, self._definitions(caller.workspace_id))
        attached = self._edited(current, data, definition, visitors=visitors)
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
        self.store.visitors_allowed(caller.workspace_id, app_id)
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

    def _record(self, caller: AdminCaller, action: AuditAction, attached: AttachedTool, data: AttachmentInput) -> None:
        """Names the changed fields. Setting values stay out of the log: they may be secrets."""
        changed = [f.name for f in fields(data) if getattr(data, f.name) is not UNSET]
        details = {
            "changed": changed,
            "enabled": attached.enabled,
            "approver": attached.approver.value,
            "mode": attached.policy.mode.value,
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
        *,
        visitors: bool,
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
            policy=_policy(current, data, definition),
        )
        if data.settings is not UNSET:
            edited = replace(edited, encrypted_settings=self._settings(current, data.settings, definition))
        confirming = edited.policy.mode is ToolMode.APPROVAL
        if edited.approver is ToolApprover.END_USER and confirming and visitors:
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
        policies = (a.policy for a in self.store.list(attached.workspace_id, called.app_id) if a.enabled)
        return (NESTED_APPROVAL,) if any(p.mode is ToolMode.APPROVAL for p in policies) else ()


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
        return MISSING_BECAUSE.get(attached.source, "removed")
    return "missing_credentials" if definition.plugin in unconfigured else None


MISSING_BECAUSE: Mapping[ToolSource, UnavailableReason] = {
    ToolSource.MCP: "not_approved",
    ToolSource.WORKFLOW: "workflow_off",
}
"""Why a source still has the tool but does not offer it. A deleted tool is detached, so it never gets here."""
SUGGESTED_POLICY = CallPolicy(ToolMode.APPROVAL)
"""Every call waits for approval until the admin loosens it (spec AC-00, decision 1)."""


def timeout_ceiling(source: ToolSource, limits: PolicyLimits) -> int:
    return limits.run_timeout_seconds if source is ToolSource.APP else limits.tool_timeout_seconds


def approval_terms(attached: AttachedTool, limits: PolicyLimits) -> ApprovalTerms:
    """Who decides and for how long, with the suggested time where the admin set none, never past the ceiling."""
    by_user = attached.approver is ToolApprover.END_USER
    suggested = limits.end_user_approval_timeout_seconds if by_user else limits.admin_approval_timeout_seconds
    seconds = min(attached.approval_timeout_seconds or suggested, limits.max_approval_timeout_seconds)
    return ApprovalTerms(attached.approver, seconds, attached.on_approval_timeout)


def _policy(current: AttachedTool, data: AttachmentInput, definition: ToolDefinition | None) -> CallPolicy:
    if data.policy is UNSET:
        return current.policy
    policy = data.policy
    if policy.condition is not None:
        if policy.mode is not ToolMode.APPROVAL:
            raise InvalidConditionError("A condition only applies to the mode `approval`.")
        if definition is None:
            raise ToolNotAvailableError
        if problems := condition_problems(policy.condition, definition.parameters):
            raise InvalidConditionError(" ".join(problems))
    return policy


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
                blocked_for_all=view.attached.policy.mode is ToolMode.BLOCKED,
                changed=view.changed,
                nested_approval=NESTED_APPROVAL in view.warnings,
            )
            for view in self.policies.states(workspace_id, app_id)
            if view.attached.enabled
        )
