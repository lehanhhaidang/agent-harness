"""Apps offered as tools (spec P3-04, items 9-12)."""

from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from libs.caller import AppId, RoleId
from services.tools.app_tools import AppToolId, AppToolInput, AppToolRecord

router = APIRouter(prefix="/console/api/app-tools", tags=["tools"])


class AppToolRequest(BaseModel):
    app_id: UUID = Field(description="The app to call. It cannot change later.")
    run_as_role_id: UUID = Field(description="The called app's role the call runs as.")
    name: str = Field(min_length=1, max_length=60, description="The tool becomes app__<name>.")
    description: str = Field(min_length=1, max_length=2000, description="When the model should ask this app.")

    def to_input(self) -> AppToolInput:
        return AppToolInput(
            app_id=AppId(self.app_id),
            run_as_role_id=RoleId(self.run_as_role_id),
            label=self.name,
            description=self.description,
        )


class AppToolResponse(BaseModel):
    id: UUID
    tool_name: str
    name: str
    description: str
    app_id: UUID
    app_name: str
    run_as_role_id: UUID
    run_as_role: str


def _response(record: AppToolRecord) -> AppToolResponse:
    return AppToolResponse(
        id=record.id,
        tool_name=record.name,
        name=record.label,
        description=record.description,
        app_id=record.app_id,
        app_name=record.app_name,
        run_as_role_id=record.run_as_role_id,
        run_as_role=record.role_name,
    )


@router.get("", response_model=list[AppToolResponse])
def list_app_tools(caller: AdminDep, services: ServicesDep) -> list[AppToolResponse]:
    return [_response(r) for r in services.app_tools.list_tools(caller)]


@router.post("", response_model=AppToolResponse, status_code=status.HTTP_201_CREATED)
def create_app_tool(body: AppToolRequest, caller: AdminDep, services: ServicesDep) -> AppToolResponse:
    return _response(services.app_tools.create(caller, body.to_input()))


@router.get("/{tool_id}", response_model=AppToolResponse)
def get_app_tool(tool_id: UUID, caller: AdminDep, services: ServicesDep) -> AppToolResponse:
    return _response(services.app_tools.get(caller, AppToolId(tool_id)))


@router.put("/{tool_id}", response_model=AppToolResponse)
def update_app_tool(tool_id: UUID, body: AppToolRequest, caller: AdminDep, services: ServicesDep) -> AppToolResponse:
    return _response(services.app_tools.update(caller, AppToolId(tool_id), body.to_input()))


@router.delete("/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_app_tool(tool_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Also deletes the runs stored for its calls."""
    services.app_tools.delete(caller, AppToolId(tool_id))
