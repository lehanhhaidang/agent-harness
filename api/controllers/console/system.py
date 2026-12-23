"""The system admin's endpoints: settings of the installation and every workspace (spec P6-10).

Everyone else, a workspace owner included, gets `404`: the area is not advertised.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from controllers.console.admission import SystemAdminDep
from extensions.dependencies import ServicesDep
from libs.caller import WorkspaceId
from services.system.contracts import SignUpSettings, SystemLimits, WorkspaceSummary

router = APIRouter(prefix="/console/api/system", tags=["system"])

MAX_LISTED = 100


class SystemWorkspaceResponse(BaseModel):
    id: UUID
    name: str
    owner_name: str
    owner_email: str
    created_at: datetime
    last_sign_in_at: datetime | None = Field(description="When the owner last signed in.")
    locked: bool
    members: int
    agents: int
    knowledge_bases: int
    documents: int
    stored_bytes: int


class SystemWorkspacesResponse(BaseModel):
    items: list[SystemWorkspaceResponse]
    total: int


class LockWorkspaceRequest(BaseModel):
    locked: bool


def _workspace(item: WorkspaceSummary) -> SystemWorkspaceResponse:
    return SystemWorkspaceResponse(
        id=item.id,
        name=item.name,
        owner_name=item.owner_name,
        owner_email=item.owner_email,
        created_at=item.created_at,
        last_sign_in_at=item.last_sign_in_at,
        locked=item.locked_at is not None,
        members=item.members,
        agents=item.agents,
        knowledge_bases=item.knowledge_bases,
        documents=item.documents,
        stored_bytes=item.stored_bytes,
    )


@router.get("/sign-up", response_model=SignUpSettings)
def get_sign_up_settings(_: SystemAdminDep, services: ServicesDep) -> SignUpSettings:
    return services.system_settings.sign_up()


@router.put("/sign-up", response_model=SignUpSettings)
def save_sign_up_settings(body: SignUpSettings, caller: SystemAdminDep, services: ServicesDep) -> SignUpSettings:
    return services.system_settings.save_sign_up(caller, body)


@router.get("/limits", response_model=SystemLimits)
def get_system_limits(_: SystemAdminDep, services: ServicesDep) -> SystemLimits:
    return services.system_settings.limits()


@router.put("/limits", response_model=SystemLimits)
def save_system_limits(body: SystemLimits, caller: SystemAdminDep, services: ServicesDep) -> SystemLimits:
    """Takes effect at once, also in the workers."""
    return services.system_settings.save_limits(caller, body)


@router.get("/workspaces", response_model=SystemWorkspacesResponse)
def list_system_workspaces(
    _: SystemAdminDep,
    services: ServicesDep,
    search: Annotated[str, Query(max_length=255)] = "",
    limit: Annotated[int, Query(ge=1, le=MAX_LISTED)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SystemWorkspacesResponse:
    page = services.system_workspaces.list(search, limit, offset)
    return SystemWorkspacesResponse(items=[_workspace(item) for item in page.items], total=page.total)


@router.put("/workspaces/{workspace_id}/lock", status_code=status.HTTP_204_NO_CONTENT)
def lock_workspace(
    workspace_id: UUID, body: LockWorkspaceRequest, caller: SystemAdminDep, services: ServicesDep
) -> None:
    """A locked workspace keeps its data; nobody can sign in to it and its agents and workflows stop answering."""
    services.system_workspaces.set_locked(caller, WorkspaceId(workspace_id), locked=body.locked)
