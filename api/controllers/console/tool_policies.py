"""Tools of an app and what each role may do with them (spec P3-06)."""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from controllers.console.providers import FormFieldResponse, field_response
from domain.tools.policy import ApprovalCondition, ApprovalRule, RoleMode
from enums.approvals import ApprovalDecision
from enums.tool_policy import RuleMatch, RuleOperator, ToolApprover, ToolMode
from enums.tools import ToolSource
from extensions.dependencies import ServicesDep
from libs.caller import AppId, RoleId
from services.providers.contracts import FormField
from services.tool_policy.contracts import (
    AppToolsView,
    AttachedToolView,
    AttachmentInput,
    AvailableTool,
)

router = APIRouter(prefix="/console/api/apps/{app_id}/tools", tags=["app-tool-policies"])

type Unavailable = Literal["missing_credentials", "not_approved", "removed"]


class RuleModel(BaseModel):
    argument: str = Field(min_length=1, max_length=200, description="An argument name, or a path like body.amount.")
    operator: RuleOperator
    value: Any = Field(default=None, description="A list for `in` and `not_in`; unused for `is_empty`.")


class ConditionModel(BaseModel):
    match: RuleMatch = RuleMatch.ANY
    rules: list[RuleModel] = Field(min_length=1, max_length=20)

    def to_condition(self) -> ApprovalCondition:
        return ApprovalCondition(self.match, tuple(ApprovalRule(r.argument, r.operator, r.value) for r in self.rules))


class RoleModeModel(BaseModel):
    mode: ToolMode
    condition: ConditionModel | None = Field(
        default=None, description="Only for `approval`: calls that do not match run at once. Omit to ask every time."
    )

    def to_mode(self) -> RoleMode:
        return RoleMode(self.mode, self.condition.to_condition() if self.condition else None)


class ToolPolicyFields(BaseModel):
    """Only the sent fields change."""

    enabled: bool = True
    settings: dict[str, str] = Field(default_factory=dict, description="Send a masked value back to keep it.")
    modes: dict[UUID, RoleModeModel] = Field(
        default_factory=dict, description="By role id; roles left out keep their mode (or get the suggested one)."
    )
    approver: ToolApprover = ToolApprover.ADMIN
    display_label: str | None = Field(default=None, max_length=100, description="Shown in the chat for this tool.")
    timeout_seconds: int | None = Field(default=None, ge=1, description="Null: the tool's own timeout.")
    calls_per_minute: int | None = Field(default=None, ge=1, description="Per end user. Null: no limit of its own.")
    approval_timeout_seconds: int | None = Field(
        default=None, ge=1, description="How long a call waits for its approver. Null: the suggested time."
    )
    on_approval_timeout: ApprovalDecision = Field(
        default=ApprovalDecision.REJECT, description="What happens to a call nobody decides about in time."
    )

    def to_input(self) -> AttachmentInput:
        sent = {name: getattr(self, name) for name in ToolPolicyFields.model_fields if name in self.model_fields_set}
        if "modes" in sent:
            sent["modes"] = {RoleId(role): mode.to_mode() for role, mode in self.modes.items()}
        return AttachmentInput(**sent)


class AttachToolRequest(ToolPolicyFields):
    tool: str = Field(min_length=1, max_length=64)


class ToolLimitsRequest(BaseModel):
    max_tool_calls: int | None = Field(ge=0, description="Per run. Null: the operator's ceiling.")


class AttachedToolResponse(BaseModel):
    tool: str
    source: ToolSource
    description: str | None = Field(description="What the model reads; null when the tool is not available.")
    parameters: dict[str, Any] | None
    enabled: bool
    settings: dict[str, str] = Field(description="Secret values are masked.")
    settings_schema: list[FormFieldResponse]
    modes: dict[UUID, RoleModeModel] = Field(description="By role id; a role that is missing is blocked.")
    approver: ToolApprover
    display_label: str | None
    timeout_seconds: int | None
    calls_per_minute: int | None
    approval_timeout_seconds: int | None
    on_approval_timeout: ApprovalDecision
    unavailable: Unavailable | None = Field(description="Why runs leave the tool out; null when it can run.")
    changed: bool = Field(description="Its definition changed since this was last saved. Saving accepts the change.")
    warnings: list[Literal["nested_approval_refused"]]


class PolicyLimitsResponse(BaseModel):
    max_tools: int
    warn_above_tools: int
    tool_timeout_seconds: int
    app_tool_timeout_seconds: int
    max_tool_calls: int
    calls_per_minute: int = Field(description="0: no ceiling.")
    admin_approval_timeout_seconds: int = Field(description="Suggested when an admin approves.")
    end_user_approval_timeout_seconds: int = Field(description="Suggested when the end user confirms.")
    max_approval_timeout_seconds: int


class AppToolsResponse(BaseModel):
    tools: list[AttachedToolResponse]
    max_tool_calls: int = Field(description="In force for one run.")
    limits: PolicyLimitsResponse = Field(description="The operator's ceilings.")


class AvailableToolResponse(BaseModel):
    tool: str
    source: ToolSource
    description: str
    parameters: dict[str, Any]
    settings_schema: list[FormFieldResponse]
    attached: bool
    unavailable: Unavailable | None
    suggested_modes: dict[UUID, RoleModeModel]


def _mode(mode: RoleMode) -> RoleModeModel:
    condition = mode.condition
    if condition is None:
        return RoleModeModel(mode=mode.mode)
    rules = [RuleModel(argument=r.argument, operator=r.operator, value=r.value) for r in condition.rules]
    return RoleModeModel(mode=mode.mode, condition=ConditionModel(match=condition.match, rules=rules))


def _attached(view: AttachedToolView, schema: tuple[FormField, ...]) -> AttachedToolResponse:
    attached, definition = view.attached, view.definition
    return AttachedToolResponse(
        tool=attached.tool,
        source=attached.source,
        description=definition.description if definition else None,
        parameters=dict(definition.parameters) if definition else None,
        enabled=attached.enabled,
        settings=dict(view.settings),
        settings_schema=[field_response(f) for f in schema],
        modes={role: _mode(mode) for role, mode in attached.modes.items()},
        approver=attached.approver,
        display_label=attached.display_label,
        timeout_seconds=attached.timeout_seconds,
        calls_per_minute=attached.calls_per_minute,
        approval_timeout_seconds=attached.approval_timeout_seconds,
        on_approval_timeout=attached.on_approval_timeout,
        unavailable=view.unavailable,
        changed=view.changed,
        warnings=["nested_approval_refused"] if view.warnings else [],
    )


def _overview(view: AppToolsView, services: ServicesDep) -> AppToolsResponse:
    limits = view.limits
    return AppToolsResponse(
        tools=[_attached(t, services.tools.settings_schema(t.attached.tool)) for t in view.tools],
        max_tool_calls=view.max_tool_calls,
        limits=PolicyLimitsResponse(
            max_tools=limits.max_tools_per_app,
            warn_above_tools=limits.warn_above_tools,
            tool_timeout_seconds=limits.tool_timeout_seconds,
            app_tool_timeout_seconds=limits.run_timeout_seconds,
            max_tool_calls=limits.max_tool_calls,
            calls_per_minute=limits.calls_per_minute,
            admin_approval_timeout_seconds=limits.admin_approval_timeout_seconds,
            end_user_approval_timeout_seconds=limits.end_user_approval_timeout_seconds,
            max_approval_timeout_seconds=limits.max_approval_timeout_seconds,
        ),
    )


def _available(tool: AvailableTool, services: ServicesDep) -> AvailableToolResponse:
    definition = tool.definition
    return AvailableToolResponse(
        tool=definition.name,
        source=definition.source,
        description=definition.description,
        parameters=dict(definition.parameters),
        settings_schema=[field_response(f) for f in services.tools.settings_schema(definition.name)],
        attached=tool.attached,
        unavailable=tool.unavailable,
        suggested_modes={role: _mode(mode) for role, mode in tool.suggested_modes.items()},
    )


@router.get("", response_model=AppToolsResponse)
def list_attached_tools(app_id: UUID, caller: AdminDep, services: ServicesDep) -> AppToolsResponse:
    return _overview(services.tool_policies.overview(caller, AppId(app_id)), services)


@router.get("/available", response_model=list[AvailableToolResponse])
def list_available_tools(app_id: UUID, caller: AdminDep, services: ServicesDep) -> list[AvailableToolResponse]:
    """Every tool of the workspace that can be attached, with the modes suggested for this app's roles."""
    return [_available(tool, services) for tool in services.tool_policies.available(caller, AppId(app_id))]


@router.put("/limits", response_model=AppToolsResponse)
def set_tool_limits(app_id: UUID, body: ToolLimitsRequest, caller: AdminDep, services: ServicesDep) -> AppToolsResponse:
    return _overview(services.tool_policies.set_max_tool_calls(caller, AppId(app_id), body.max_tool_calls), services)


@router.post("", response_model=AttachedToolResponse, status_code=status.HTTP_201_CREATED)
def attach_tool(app_id: UUID, body: AttachToolRequest, caller: AdminDep, services: ServicesDep) -> AttachedToolResponse:
    """Roles without a mode in the request get the suggested one."""
    view = services.tool_policies.attach(caller, AppId(app_id), body.tool, body.to_input())
    return _attached(view, services.tools.settings_schema(body.tool))


@router.patch("/{tool}", response_model=AttachedToolResponse)
def edit_attached_tool(
    app_id: UUID, tool: str, body: ToolPolicyFields, caller: AdminDep, services: ServicesDep
) -> AttachedToolResponse:
    view = services.tool_policies.edit(caller, AppId(app_id), tool, body.to_input())
    return _attached(view, services.tools.settings_schema(tool))


@router.delete("/{tool}", status_code=status.HTTP_204_NO_CONTENT)
def detach_tool(app_id: UUID, tool: str, caller: AdminDep, services: ServicesDep) -> None:
    services.tool_policies.detach(caller, AppId(app_id), tool)
