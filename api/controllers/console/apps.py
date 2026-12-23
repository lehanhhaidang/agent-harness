"""Apps and their versioned prompt."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from domain.prompts.template import MAX_PROMPT_LENGTH
from enums.apps import AppUseKind
from enums.deployments import DeploymentKind
from extensions.dependencies import ServicesDep
from services.apps.contracts import (
    MAX_MEMORY_TOKENS,
    MIN_MEMORY_TOKENS,
    SUGGESTED_MEMORY_TOKENS,
    AppId,
    AppRecord,
    ModelChoice,
    PromptState,
    PromptVersionRecord,
)
from services.apps.deletion import AppDeletionPreview
from services.apps.service import AppSettingsInput
from services.chat.usage import MAX_DAYS, DailyUsage

router = APIRouter(prefix="/console/api/apps", tags=["apps"])


class ModelChoiceBody(BaseModel):
    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=200)


class AppSettingsBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    model: ModelChoiceBody = Field(default_factory=ModelChoiceBody)
    show_tool_activity: bool = Field(default=True, description="Show end users which tools an answer used.")
    memory_tokens: int = Field(
        default=SUGGESTED_MEMORY_TOKENS,
        ge=MIN_MEMORY_TOKENS,
        le=MAX_MEMORY_TOKENS,
        description="The most tokens of earlier conversation one prompt carries.",
    )
    summarize_history: bool = Field(
        default=True, description="Summarize the older part of a long conversation instead of only leaving it out."
    )


class CreateAppBody(AppSettingsBody):
    starter_prompt: str | None = Field(
        default=None,
        description=(
            "Non-blank: the app starts with this prompt published. The Admin UI sends one in the admin's language."
        ),
    )


class AppResponse(BaseModel):
    id: UUID
    name: str
    model: ModelChoiceBody
    show_tool_activity: bool
    memory_tokens: int
    summarize_history: bool
    created_at: datetime


class AppUseResponse(BaseModel):
    kind: AppUseKind
    id: UUID
    name: str


class AppChannelResponse(BaseModel):
    id: UUID
    kind: DeploymentKind
    channel: str | None = Field(description="The messaging platform of a `channel` deployment.")
    name: str
    enabled: bool


class AppDeletionResponse(BaseModel):
    used_by: list[AppUseResponse] = Field(description="Empty when the app can be deleted now.")
    channels: list[AppChannelResponse] = Field(description="They stop working when the app is deleted.")
    conversation_count: int


class DraftBody(BaseModel):
    content: str = Field(max_length=MAX_PROMPT_LENGTH)


class RollbackBody(BaseModel):
    version: int = Field(ge=1)


class PromptVersionResponse(BaseModel):
    version: int
    content: str
    published_at: datetime
    published_by: UUID | None


class PromptStateResponse(BaseModel):
    app_id: UUID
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
        model=_choice(body.model),
        show_tool_activity=body.show_tool_activity,
        memory_tokens=body.memory_tokens,
        summarize_history=body.summarize_history,
    )


def _app(record: AppRecord) -> AppResponse:
    settings = record.settings
    return AppResponse(
        id=record.id,
        name=settings.name,
        model=_choice_body(settings.model),
        show_tool_activity=settings.show_tool_activity,
        memory_tokens=settings.memory_tokens,
        summarize_history=settings.summarize_history,
        created_at=record.created_at,
    )


def _deletion(preview: AppDeletionPreview) -> AppDeletionResponse:
    return AppDeletionResponse(
        used_by=[AppUseResponse(kind=u.kind, id=u.id, name=u.name) for u in preview.used_by],
        channels=[
            AppChannelResponse(id=c.id, kind=c.kind, channel=c.channel, name=c.name, enabled=c.enabled)
            for c in preview.channels
        ],
        conversation_count=preview.conversation_count,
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
        app_id=state.app_id,
        draft=state.draft,
        published_version=state.published_version,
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


@router.get("/{app_id}/deletion", response_model=AppDeletionResponse)
def preview_app_deletion(app_id: UUID, caller: AdminDep, services: ServicesDep) -> AppDeletionResponse:
    """What deleting the app would take away, and what keeps it from being deleted."""
    return _deletion(services.app_deletion.preview(caller, AppId(app_id)))


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_app(app_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Delete the app with its channels and conversations, for good.

    Refused with `app_in_use` (and what uses it in `used_by`) while something else uses the app.
    """
    services.app_deletion.delete(caller, AppId(app_id))


@router.get("/{app_id}/prompt", response_model=PromptStateResponse)
def get_prompt(app_id: UUID, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    return _prompt(services.prompts.state(caller, AppId(app_id)))


@router.put("/{app_id}/prompt/draft", response_model=PromptStateResponse)
def save_prompt_draft(app_id: UUID, body: DraftBody, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    return _prompt(services.prompts.save_draft(caller, AppId(app_id), body.content))


@router.post("/{app_id}/prompt/publish", response_model=PromptStateResponse)
def publish_prompt(app_id: UUID, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    return _prompt(services.prompts.publish(caller, AppId(app_id)))


@router.post("/{app_id}/prompt/rollback", response_model=PromptStateResponse)
def rollback_prompt(app_id: UUID, body: RollbackBody, caller: AdminDep, services: ServicesDep) -> PromptStateResponse:
    """Copy an old version into the draft. Nothing changes for end users until the draft is published."""
    return _prompt(services.prompts.rollback(caller, AppId(app_id), body.version))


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
    app_id: UUID, caller: AdminDep, services: ServicesDep, days: Annotated[int, Query(ge=1, le=MAX_DAYS)] = 30
) -> list[DailyUsageResponse]:
    """Finished runs and tokens per UTC day."""
    return [_usage(row) for row in services.usage.daily(caller, AppId(app_id), days)]
