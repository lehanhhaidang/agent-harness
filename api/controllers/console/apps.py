"""Apps, their end-user roles, and each role's versioned prompt."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.apps.contracts import (
    AppId,
    AppRecord,
    ModelChoice,
    PromptState,
    PromptVersionRecord,
    RoleId,
    RoleRecord,
)
from services.apps.service import AppSettingsInput
from services.chat.usage import DailyUsage

router = APIRouter(prefix="/console/api/apps", tags=["apps"])


class ModelChoiceBody(BaseModel):
    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=200)


class AppSettingsBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    allowed_origins: list[str] = Field(default_factory=list, max_length=50)
    model: ModelChoiceBody = Field(default_factory=ModelChoiceBody)
    anonymous_enabled: bool = False
    anonymous_role: str | None = None
    jwt_issuer: str | None = Field(default=None, max_length=2048)
    jwt_audience: str | None = Field(default=None, max_length=2048)
    jwks_url: str | None = Field(default=None, max_length=2048)
    roles_claim: str = Field(default="roles", max_length=255)
    history_enabled: bool = True
    show_tool_activity: bool = Field(default=True, description="Show end users which tools an answer used.")


class CreateAppBody(AppSettingsBody):
    starter_prompt: str | None = Field(
        default=None,
        description=(
            "Non-blank: the app starts with the role `default` and this prompt published. "
            "The Admin UI sends one in the admin's language."
        ),
    )


class AppResponse(BaseModel):
    id: UUID
    app_code: str
    site_key: str
    name: str
    allowed_origins: list[str]
    model: ModelChoiceBody
    anonymous_enabled: bool
    anonymous_role: str | None
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    roles_claim: str
    history_enabled: bool
    show_tool_activity: bool
    created_at: datetime


class NewRoleBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    model: ModelChoiceBody = Field(default_factory=ModelChoiceBody)


class RoleResponse(BaseModel):
    id: UUID
    app_id: UUID
    name: str
    model: ModelChoiceBody
    published_version: int | None


class DraftBody(BaseModel):
    content: str = Field(max_length=50_000)


class RollbackBody(BaseModel):
    version: int = Field(ge=1)


class PromptVersionResponse(BaseModel):
    version: int
    content: str
    published_at: datetime
    published_by: UUID | None


class PromptStateResponse(BaseModel):
    role: RoleResponse
    draft: str
    published_version: int | None
    history: list[PromptVersionResponse]


def _choice(body: ModelChoiceBody) -> ModelChoice:
    return ModelChoice(provider=body.provider, model=body.model)


def _choice_body(choice: ModelChoice) -> ModelChoiceBody:
    return ModelChoiceBody(provider=choice.provider, model=choice.model)


def _settings(body: AppSettingsBody) -> AppSettingsInput:
    return AppSettingsInput(
        name=body.name,
        allowed_origins=body.allowed_origins,
        model=_choice(body.model),
        anonymous_enabled=body.anonymous_enabled,
        anonymous_role=body.anonymous_role,
        jwt_issuer=body.jwt_issuer,
        jwt_audience=body.jwt_audience,
        jwks_url=body.jwks_url,
        roles_claim=body.roles_claim,
        history_enabled=body.history_enabled,
        show_tool_activity=body.show_tool_activity,
    )


def _app(record: AppRecord) -> AppResponse:
    settings = record.settings
    return AppResponse(
        id=record.id,
        app_code=record.app_code,
        site_key=record.site_key,
        name=settings.name,
        allowed_origins=list(settings.allowed_origins),
        model=_choice_body(settings.model),
        anonymous_enabled=settings.anonymous_enabled,
        anonymous_role=settings.anonymous_role,
        jwt_issuer=settings.jwt_issuer,
        jwt_audience=settings.jwt_audience,
        jwks_url=settings.jwks_url,
        roles_claim=settings.roles_claim,
        history_enabled=settings.history_enabled,
        show_tool_activity=settings.show_tool_activity,
        created_at=record.created_at,
    )


def _role(record: RoleRecord) -> RoleResponse:
    return RoleResponse(
        id=record.id,
        app_id=record.app_id,
        name=record.name,
        model=_choice_body(record.model),
        published_version=record.published_version,
    )


def _version(record: PromptVersionRecord) -> PromptVersionResponse:
    return PromptVersionResponse(
        version=record.version,
        content=record.content,
        published_at=record.published_at,
        published_by=record.published_by,
    )


def _prompt(state: PromptState) -> PromptStateResponse:
    return PromptStateResponse(
        role=_role(state.role),
        draft=state.draft,
        published_version=state.role.published_version,
        history=[_version(v) for v in state.history],
    )


@router.get("", response_model=list[AppResponse])
def list_apps(caller: AdminDep, services: ServicesDep) -> list[AppResponse]:
    return [_app(app) for app in services.apps.list_apps(caller)]


@router.post("", response_model=AppResponse, status_code=status.HTTP_201_CREATED)
def create_app(body: CreateAppBody, caller: AdminDep, services: ServicesDep) -> AppResponse:
    return _app(services.apps.create(caller, _settings(body), starter_prompt=body.starter_prompt))


@router.get("/{app_id}", response_model=AppResponse)
def get_app(app_id: UUID, caller: AdminDep, services: ServicesDep) -> AppResponse:
    return _app(services.apps.get(caller, AppId(app_id)))


@router.put("/{app_id}", response_model=AppResponse)
def update_app(app_id: UUID, body: AppSettingsBody, caller: AdminDep, services: ServicesDep) -> AppResponse:
    return _app(services.apps.update(caller, AppId(app_id), _settings(body)))


@router.post("/{app_id}/site-key", response_model=AppResponse)
def rotate_site_key(app_id: UUID, caller: AdminDep, services: ServicesDep) -> AppResponse:
    """Issue a new public site key. Pages embedding the old key stop working for anonymous visitors."""
    return _app(services.apps.rotate_site_key(caller, AppId(app_id)))


@router.get("/{app_id}/roles", response_model=list[RoleResponse])
def list_roles(app_id: UUID, caller: AdminDep, services: ServicesDep) -> list[RoleResponse]:
    return [_role(role) for role in services.apps.list_roles(caller, AppId(app_id))]


@router.post("/{app_id}/roles", response_model=RoleResponse, status_code=status.HTTP_201_CREATED)
def add_role(app_id: UUID, body: NewRoleBody, caller: AdminDep, services: ServicesDep) -> RoleResponse:
    return _role(services.apps.add_role(caller, AppId(app_id), body.name, _choice(body.model)))


@router.put("/roles/{role_id}/model", response_model=RoleResponse)
def set_role_model(role_id: UUID, body: ModelChoiceBody, caller: AdminDep, services: ServicesDep) -> RoleResponse:
    return _role(services.apps.set_role_model(caller, RoleId(role_id), _choice(body)))


@router.delete("/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(role_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.apps.delete_role(caller, RoleId(role_id))


@router.get("/roles/{role_id}/prompt", response_model=PromptStateResponse)
def get_prompt(role_id: UUID, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    return _prompt(services.prompts.state(caller, RoleId(role_id)))


@router.put("/roles/{role_id}/prompt/draft", response_model=PromptStateResponse)
def save_prompt_draft(role_id: UUID, body: DraftBody, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    return _prompt(services.prompts.save_draft(caller, RoleId(role_id), body.content))


@router.post("/roles/{role_id}/prompt/publish", response_model=PromptStateResponse)
def publish_prompt(role_id: UUID, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    return _prompt(services.prompts.publish(caller, RoleId(role_id)))


@router.post("/roles/{role_id}/prompt/rollback", response_model=PromptStateResponse)
def rollback_prompt(role_id: UUID, body: RollbackBody, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    """Copy an old version into the draft. Nothing changes for end users until the draft is published."""
    return _prompt(services.prompts.rollback(caller, RoleId(role_id), body.version))


class DailyUsageResponse(BaseModel):
    day: date
    messages: int
    failed: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int


def _usage(row: DailyUsage) -> DailyUsageResponse:
    return DailyUsageResponse(
        day=row.day,
        messages=row.messages,
        failed=row.failed,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cache_read_tokens=row.cache_read_tokens,
        cache_write_tokens=row.cache_write_tokens,
    )


@router.get("/{app_id}/usage", response_model=list[DailyUsageResponse])
def get_app_usage(
    app_id: UUID, caller: AdminDep, services: ServicesDep, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> list[DailyUsageResponse]:
    """Finished runs and tokens per UTC day."""
    return [_usage(row) for row in services.usage.daily(caller, AppId(app_id), days)]
