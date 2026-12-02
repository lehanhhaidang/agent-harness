"""Table constraints that protect account and membership invariants."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.accounts import WorkspaceRole
from models import Account, Workspace, WorkspaceMember


def make_account(email: str) -> Account:
    return Account(email=email, name="Admin", password_hash="hash")


def test_member_round_trip_keeps_enum_and_timestamps(session_factory: sessionmaker[Session]) -> None:
    with session_factory.begin() as session:
        workspace, account = Workspace(name="Default"), make_account("owner@example.com")
        session.add_all([workspace, account])
        session.flush()
        session.add(WorkspaceMember(workspace_id=workspace.id, account_id=account.id, role=WorkspaceRole.OWNER))

    with session_factory() as session:
        member = session.query(WorkspaceMember).one()

    assert member.role is WorkspaceRole.OWNER
    assert member.created_at.tzinfo is not None


def test_account_email_is_unique(session_factory: sessionmaker[Session]) -> None:
    with pytest.raises(IntegrityError), session_factory.begin() as session:
        session.add_all([make_account("a@example.com"), make_account("a@example.com")])


def test_membership_is_unique_per_workspace_and_account(session_factory: sessionmaker[Session]) -> None:
    with session_factory.begin() as session:
        workspace, account = Workspace(name="Default"), make_account("b@example.com")
        session.add_all([workspace, account])

    with pytest.raises(IntegrityError), session_factory.begin() as session:
        session.add_all(
            [
                WorkspaceMember(workspace_id=workspace.id, account_id=account.id, role=WorkspaceRole.OWNER),
                WorkspaceMember(workspace_id=workspace.id, account_id=account.id, role=WorkspaceRole.ADMIN),
            ]
        )
