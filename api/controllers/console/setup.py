"""First-run setup endpoints. Unauthenticated; refused once setup is done."""

from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr, Field

from extensions.dependencies import ServicesDep
from services.accounts.contracts import PASSWORD_MAX, PASSWORD_MIN
from services.accounts.setup import SetupInput

router = APIRouter(prefix="/console/api/setup", tags=["setup"])


class SetupStatusResponse(BaseModel):
    done: bool
    init_password_required: bool
    sign_up_allowed: bool = Field(description="Whether anyone may create an account with its own workspace.")


class SetupRequest(BaseModel):
    workspace_name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    init_password: str | None = Field(default=None, description="Required when the server sets INIT_PASSWORD.")


class SetupResponse(BaseModel):
    workspace_id: UUID


@router.get("", response_model=SetupStatusResponse)
def get_setup_status(services: ServicesDep) -> SetupStatusResponse:
    result = services.setup.status()
    return SetupStatusResponse(
        done=result.done,
        init_password_required=result.init_password_required,
        sign_up_allowed=services.registration.is_open(),
    )


@router.post("", response_model=SetupResponse, status_code=status.HTTP_201_CREATED)
def run_setup(body: SetupRequest, services: ServicesDep) -> SetupResponse:
    workspace_id = services.setup.run(
        SetupInput(
            workspace_name=body.workspace_name,
            owner_email=body.email,
            owner_name=body.name,
            owner_password=body.password,
            init_password=body.init_password,
        )
    )
    return SetupResponse(workspace_id=workspace_id)
