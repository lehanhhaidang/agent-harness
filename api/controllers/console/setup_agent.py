"""The Setup Agent's workspace settings, and hiding it from every other admin request (spec P4-03)."""

from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.apps.contracts import AppNotFoundError, ModelChoice, RoleNotFoundError
from services.deployments.contracts import DeploymentNotFoundError
from services.knowledge.contracts import KnowledgeBaseNotFoundError
from services.setup_agent.contracts import SetupAgentSettings

router = APIRouter(prefix="/console/api/setup-agent", tags=["setup agent"])

HIDDEN_PATH_PARAMS = {
    "app_id": ("app", AppNotFoundError),
    "role_id": ("role", RoleNotFoundError),
    "deployment_id": ("deployment", DeploymentNotFoundError),
    "kb_id": ("kb", KnowledgeBaseNotFoundError),
}


class ModelBody(BaseModel):
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)


class SetupAgentBody(BaseModel):
    enabled: bool
    model: ModelBody | None = Field(
        default=None, description="Null uses the first provider with a saved key, with its suggested model."
    )


class SetupAgentResponse(BaseModel):
    enabled: bool
    provider: str | None
    model: str | None
    ready: bool = Field(description="The model's provider has a saved key; otherwise the Admin UI shows the welcome.")


def _response(settings: SetupAgentSettings) -> SetupAgentResponse:
    return SetupAgentResponse(
        enabled=settings.enabled, provider=settings.model.provider, model=settings.model.model, ready=settings.ready
    )


@router.get("", response_model=SetupAgentResponse)
def get_setup_agent(caller: AdminDep, services: ServicesDep) -> SetupAgentResponse:
    """Whether the Setup Agent is on, the model it uses, and whether it can answer."""
    return _response(services.setup_agent.settings(caller))


@router.put("", response_model=SetupAgentResponse)
def update_setup_agent(body: SetupAgentBody, caller: AdminDep, services: ServicesDep) -> SetupAgentResponse:
    """Turn the Setup Agent on or off and choose its model."""
    model = None if body.model is None else ModelChoice(provider=body.model.provider, model=body.model.model)
    return _response(services.setup_agent.update(caller, body.enabled, model))


def hide_setup_agent(request: Request, services: ServicesDep) -> None:
    """A console request naming the Setup Agent's app, role, deployment, or guide gets the same `404` as a missing
    one (spec P4-03, item 7). Runs before the route's own admission, so it reveals nothing to anyone."""
    for param, (kind, missing) in HIDDEN_PATH_PARAMS.items():
        raw = request.path_params.get(param)
        if raw is None:
            continue
        try:
            resource_id = UUID(str(raw))
        except ValueError:
            continue
        if services.setup_agent.hides(kind, resource_id):
            raise missing
