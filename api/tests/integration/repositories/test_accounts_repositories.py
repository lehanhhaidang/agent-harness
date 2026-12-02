"""SQL account and setup stores against a real PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy.orm import Session, sessionmaker

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, WorkspaceId
from repositories.accounts.account_repository import SqlAccountStore
from repositories.accounts.setup_repository import SqlSetupStore
from services.accounts.contracts import (
    EmailTakenError,
    MemberNotFoundError,
    NewAccount,
    SetupAlreadyDoneError,
)
from tests.fakes.accounts import FIXED_NOW


def owner(email: str = "owner@example.com") -> NewAccount:
    return NewAccount(email=email, name="Owner", password_hash="hash")


def test_setup_creates_owner_membership_once(session_factory: sessionmaker[Session]) -> None:
    setup, accounts = SqlSetupStore(session_factory), SqlAccountStore(session_factory)

    workspace_id = setup.complete_setup("Default", owner(), FIXED_NOW)

    assert setup.is_setup_done()
    candidate = accounts.find_login_candidate("owner@example.com")
    assert candidate is not None
    assert (candidate.workspace_id, candidate.role) == (workspace_id, WorkspaceRole.OWNER)
    with pytest.raises(SetupAlreadyDoneError):
        setup.complete_setup("Second", owner("other@example.com"), FIXED_NOW)


def test_members_are_scoped_to_their_workspace(session_factory: sessionmaker[Session]) -> None:
    accounts = SqlAccountStore(session_factory)
    workspace_id = SqlSetupStore(session_factory).complete_setup("Default", owner(), FIXED_NOW)

    admin = accounts.add_member(workspace_id, owner("admin@example.com"), WorkspaceRole.ADMIN)

    assert [m.role for m in accounts.list_members(workspace_id)] == [WorkspaceRole.OWNER, WorkspaceRole.ADMIN]
    assert accounts.list_members(WorkspaceId(uuid4())) == []
    assert accounts.find_membership(admin.account.id, WorkspaceId(uuid4())) is None


def test_add_member_rejects_a_used_email(session_factory: sessionmaker[Session]) -> None:
    accounts = SqlAccountStore(session_factory)
    workspace_id = SqlSetupStore(session_factory).complete_setup("Default", owner(), FIXED_NOW)

    with pytest.raises(EmailTakenError):
        accounts.add_member(workspace_id, owner(), WorkspaceRole.ADMIN)


def test_remove_member_never_removes_the_owner(session_factory: sessionmaker[Session]) -> None:
    accounts = SqlAccountStore(session_factory)
    workspace_id = SqlSetupStore(session_factory).complete_setup("Default", owner(), FIXED_NOW)
    owner_id = accounts.list_members(workspace_id)[0].account.id
    admin = accounts.add_member(workspace_id, owner("admin@example.com"), WorkspaceRole.ADMIN)

    with pytest.raises(MemberNotFoundError):
        accounts.remove_member(workspace_id, owner_id)
    with pytest.raises(MemberNotFoundError):
        accounts.remove_member(WorkspaceId(uuid4()), admin.account.id)

    accounts.remove_member(workspace_id, admin.account.id)
    assert accounts.find_login_candidate("admin@example.com") is None
    assert accounts.find_membership(AccountId(owner_id), workspace_id) is not None
