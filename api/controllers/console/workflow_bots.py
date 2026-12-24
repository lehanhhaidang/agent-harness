"""The bots people write to when they talk to a workflow (spec W10-10)."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from controllers.console.deployments import AllowedChannelUserSchema, DeploymentResponse, deployment_response
from enums.channels import ChannelAccessMode
from enums.deployments import DeploymentKind
from extensions.dependencies import ServicesDep
from libs.caller import DeploymentId
from services.channels.chat import MAX_WELCOME_MESSAGE_LENGTH
from services.channels.contracts import AllowedChannelUser, ConnectionId
from services.deployments.contracts import ChannelAccess, DeploymentPatch
from services.workflows.contracts import WorkflowId

router = APIRouter(prefix="/console/api/workflows/{workflow_id}/chats", tags=["workflows"])


class NewWorkflowBotBody(BaseModel):
    connection_id: UUID
    access_mode: ChannelAccessMode = Field(description="Who may write to it. Chosen every time: a message acts.")
    allowed_users: list[AllowedChannelUserSchema] = Field(default_factory=list)
    welcome_message: str | None = Field(default=None, max_length=MAX_WELCOME_MESSAGE_LENGTH)


class NewWorkflowChatBody(BaseModel):
    kind: Literal["widget", "api"]
    name: str = Field(min_length=1, max_length=128)


class WorkflowBotPatchBody(BaseModel):
    """Only the sent fields change."""

    enabled: bool | None = None
    access_mode: ChannelAccessMode | None = None
    allowed_users: list[AllowedChannelUserSchema] | None = None
    welcome_message: str | None = Field(default=None, max_length=MAX_WELCOME_MESSAGE_LENGTH)


def _users(users: list[AllowedChannelUserSchema]) -> tuple[AllowedChannelUser, ...]:
    return tuple(AllowedChannelUser(id=u.id, name=u.name, username=u.username) for u in users)


@router.get("", response_model=list[DeploymentResponse])
def list_workflow_bots(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[DeploymentResponse]:
    return [deployment_response(bot) for bot in services.workflow_bots.list(caller, WorkflowId(workflow_id))]


@router.post("", response_model=DeploymentResponse, status_code=status.HTTP_201_CREATED)
def connect_workflow_bot(
    workflow_id: UUID, body: NewWorkflowBotBody, caller: AdminDep, services: ServicesDep
) -> DeploymentResponse:
    """Let people start the workflow by writing to a connected bot."""
    access = ChannelAccess(body.access_mode, _users(body.allowed_users), (body.welcome_message or "").strip() or None)
    bot = services.workflow_bots.connect(caller, WorkflowId(workflow_id), ConnectionId(body.connection_id), access)
    return deployment_response(bot)


@router.post("/deployments", response_model=DeploymentResponse, status_code=status.HTTP_201_CREATED)
def add_workflow_chat(
    workflow_id: UUID, body: NewWorkflowChatBody, caller: AdminDep, services: ServicesDep
) -> DeploymentResponse:
    """Add a widget or an API that talks to the workflow, switched off. The `/deployments` routes manage it."""
    return deployment_response(
        services.workflow_bots.add(caller, WorkflowId(workflow_id), DeploymentKind(body.kind), body.name)
    )


@router.patch("/{bot_id}", response_model=DeploymentResponse)
def update_workflow_bot(
    workflow_id: UUID, bot_id: UUID, body: WorkflowBotPatchBody, caller: AdminDep, services: ServicesDep
) -> DeploymentResponse:
    names = {"access_mode": "channel_access_mode"}
    patch = DeploymentPatch(
        fields=frozenset(names.get(name, name) for name in body.model_fields_set),
        enabled=body.enabled,
        channel_access_mode=body.access_mode,
        allowed_users=None if body.allowed_users is None else _users(body.allowed_users),
        welcome_message=body.welcome_message,
    )
    return deployment_response(
        services.workflow_bots.change(caller, WorkflowId(workflow_id), DeploymentId(bot_id), patch)
    )


@router.delete("/{bot_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_workflow_bot(workflow_id: UUID, bot_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.workflow_bots.remove(caller, WorkflowId(workflow_id), DeploymentId(bot_id))
