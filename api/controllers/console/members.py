"""Workspace members. Listing is open to every admin; changes are owner-only (enforced by the use case)."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from libs.caller import AccountId
from services.accounts.contracts import MemberRecord
from services.accounts.members import NewAdminInput

router = APIRouter(prefix="/console/api/members", tags=["members"])


class MemberResponse(BaseModel):
    account_id: UUID
    email: str
    name: str
    role: str
    status: str
    joined_at: datetime


class NewAdminRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)


def _member_response(member: MemberRecord) -> MemberResponse:
    return MemberResponse(
        account_id=member.account.id,
        email=member.account.email,
        name=member.account.name,
        role=member.role.value,
        status=member.account.status.value,
        joined_at=member.joined_at,
    )


@router.get("", response_model=list[MemberResponse])
def list_members(caller: AdminDep, services: ServicesDep) -> list[MemberResponse]:
    return [_member_response(member) for member in services.members.list(caller)]


@router.post("", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
def add_admin(body: NewAdminRequest, caller: AdminDep, services: ServicesDep) -> MemberResponse:
    member = services.members.add_admin(caller, NewAdminInput(email=body.email, name=body.name, password=body.password))
    return _member_response(member)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_admin(account_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.members.remove_admin(caller, AccountId(account_id))
