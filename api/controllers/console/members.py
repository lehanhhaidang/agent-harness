"""Workspace members. Owners and admins list them; the owner manages admins, owners and admins manage members."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr, Field

from controllers.console.admission import AdminDep
from enums.accounts import WorkspaceRole
from extensions.dependencies import ServicesDep
from libs.caller import AccountId
from services.accounts.contracts import PASSWORD_MAX, PASSWORD_MIN, MemberRecord
from services.accounts.members import NewMemberInput

router = APIRouter(prefix="/console/api/members", tags=["members"])


class MemberResponse(BaseModel):
    account_id: UUID
    email: str
    name: str
    role: str
    status: str
    joined_at: datetime


class NewMemberRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    role: Literal["admin", "member"] = Field(
        default="admin", description="`member` may only chat on private standalone pages."
    )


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
def add_member(body: NewMemberRequest, caller: AdminDep, services: ServicesDep) -> MemberResponse:
    member = services.members.add(
        caller,
        NewMemberInput(email=body.email, name=body.name, password=body.password, role=WorkspaceRole(body.role)),
    )
    return _member_response(member)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(account_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.members.remove(caller, AccountId(account_id))
