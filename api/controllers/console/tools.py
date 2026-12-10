"""Tool plugins: installed native tools, encrypted credentials, and connection checks (spec P3-02)."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from controllers.console.providers import (
    ConnectionCheckResponse,
    CredentialsRequest,
    FormFieldResponse,
    field_response,
)
from enums.tools import ToolSource
from extensions.dependencies import ServicesDep
from services.providers.contracts import ConnectionCheck, MaskedCredentials
from services.tools.contracts import ToolPluginSummary, ToolSpec
from services.tools.trial import ToolTrial

router = APIRouter(prefix="/console/api/tools", tags=["tools"])


class ToolHintsResponse(BaseModel):
    read_only: bool
    destructive: bool


class ToolResponse(BaseModel):
    name: str
    label: str
    description: str
    parameters: dict[str, object] = Field(description="JSON schema of the arguments the model fills.")
    settings_schema: list[FormFieldResponse] = Field(description="Values the admin sets when attaching the tool.")
    hints: ToolHintsResponse


class ToolPluginResponse(BaseModel):
    name: str
    label: str
    description: str
    configured: bool = Field(description="Credentials are saved, or the plugin needs none.")
    credential_schema: list[FormFieldResponse]
    tools: list[ToolResponse]


class ToolCredentialsResponse(BaseModel):
    plugin: str
    values: dict[str, str] = Field(description="Secret fields are masked. Send a masked value back to keep it.")


class ToolCheckRequest(BaseModel):
    values: dict[str, str] | None = Field(
        default=None, description="Unsaved values to check; omit to check saved ones."
    )


class ToolUseResponse(BaseModel):
    tool: str
    source: ToolSource
    source_id: str = Field(description="The plugin's name, or the id of the import, MCP server, or app tool.")
    app_id: UUID
    app_name: str


class TryToolRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    settings: dict[str, str] = Field(
        default_factory=dict, description="Per-app settings of the tool, for this call only."
    )


class TryToolResponse(BaseModel):
    text: str = Field(description="What the model would read.")
    error_code: str | None = Field(description="Set when the tool failed.")
    latency_ms: int
    truncated: bool


def _tool(spec: ToolSpec) -> ToolResponse:
    return ToolResponse(
        name=spec.name,
        label=spec.label,
        description=spec.description,
        parameters=dict(spec.parameters),
        settings_schema=[field_response(f) for f in spec.settings_schema],
        hints=ToolHintsResponse(read_only=spec.hints.read_only, destructive=spec.hints.destructive),
    )


def _plugin(summary: ToolPluginSummary) -> ToolPluginResponse:
    manifest = summary.manifest
    return ToolPluginResponse(
        name=manifest.name,
        label=manifest.label,
        description=manifest.description,
        configured=summary.configured,
        credential_schema=[field_response(f) for f in manifest.credential_schema],
        tools=[_tool(spec) for spec in manifest.tools],
    )


def _credentials(masked: MaskedCredentials) -> ToolCredentialsResponse:
    return ToolCredentialsResponse(plugin=masked.provider, values=dict(masked.values))


def _check(result: ConnectionCheck) -> ConnectionCheckResponse:
    kind = result.error_kind.value if result.error_kind else None
    return ConnectionCheckResponse(ok=result.ok, error_kind=kind, message=result.message)


@router.get("", response_model=list[ToolPluginResponse])
def list_tool_plugins(caller: AdminDep, services: ServicesDep) -> list[ToolPluginResponse]:
    return [_plugin(summary) for summary in services.tools.list_plugins(caller)]


@router.get("/usage", response_model=list[ToolUseResponse])
def list_tool_uses(caller: AdminDep, services: ServicesDep) -> list[ToolUseResponse]:
    """Which apps have which tools attached, for every source of tools."""
    return [
        ToolUseResponse(tool=u.tool, source=u.source, source_id=u.source_id, app_id=u.app_id, app_name=u.app_name)
        for u in services.tool_policies.uses(caller)
    ]


@router.post("/{tool}/try", response_model=TryToolResponse)
def try_tool(tool: str, body: TryToolRequest, caller: AdminDep, services: ServicesDep) -> TryToolResponse:
    """One real call, with the workspace's credentials. It is recorded in the audit log."""
    result = services.tool_trials.try_tool(caller, tool, ToolTrial(body.arguments, body.settings))
    return TryToolResponse(
        text=result.outcome.text,
        error_code=result.outcome.error_code,
        latency_ms=result.latency_ms,
        truncated=result.truncated,
    )


@router.get("/{plugin}/credentials", response_model=ToolCredentialsResponse)
def get_tool_credentials(plugin: str, caller: AdminDep, services: ServicesDep) -> ToolCredentialsResponse:
    return _credentials(services.tools.get_credentials(caller, plugin))


@router.put("/{plugin}/credentials", response_model=ToolCredentialsResponse)
def save_tool_credentials(
    plugin: str, body: CredentialsRequest, caller: AdminDep, services: ServicesDep
) -> ToolCredentialsResponse:
    return _credentials(services.tools.save_credentials(caller, plugin, body.values))


@router.delete("/{plugin}/credentials", status_code=status.HTTP_204_NO_CONTENT)
def delete_tool_credentials(plugin: str, caller: AdminDep, services: ServicesDep) -> None:
    services.tools.delete_credentials(caller, plugin)


@router.post("/{plugin}/check", response_model=ConnectionCheckResponse)
def check_tool_connection(
    plugin: str, body: ToolCheckRequest, caller: AdminDep, services: ServicesDep
) -> ConnectionCheckResponse:
    """Makes one real, minimal call: a one-result search, or an SMTP login without sending."""
    return _check(services.tools.check_connection(caller, plugin, body.values))
