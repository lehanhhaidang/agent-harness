"""SQL implementation of `AccountStore`.

Owner scoping: every membership query filters by `workspace_id`. An account
belongs to one workspace in a self-hosted install; when it belongs to several,
sign-in uses its oldest membership.
"""

from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, WorkspaceId
from models import Account, Workspace, WorkspaceMember
from services.accounts.contracts import (
    AccountRecord,
    EmailTakenError,
    LoginCandidate,
    MemberNotFoundError,
    MemberRecord,
    NewAccount,
)


def _account_record(account: Account) -> AccountRecord:
    return AccountRecord(id=AccountId(account.id), email=account.email, name=account.name, status=account.status)


def _candidate(account: Account, member: WorkspaceMember, workspace: Workspace) -> LoginCandidate:
    return LoginCandidate(
        account=_account_record(account),
        password_hash=account.password_hash,
        workspace_id=WorkspaceId(member.workspace_id),
        workspace_name=workspace.name,
        role=member.role,
        session_version=account.session_version,
        is_system_admin=account.is_system_admin,
        workspace_locked=workspace.locked_at is not None,
    )


class SqlAccountStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def find_login_candidate(self, email: str) -> LoginCandidate | None:
        statement = (
            select(Account, WorkspaceMember, Workspace)
            .join(WorkspaceMember, WorkspaceMember.account_id == Account.id)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(Account.email == email)
            .order_by(WorkspaceMember.created_at)
            .limit(1)
        )
        with self._sessions() as session:
            row = session.execute(statement).first()
            return _candidate(*row) if row else None

    def find_membership(self, account_id: AccountId, workspace_id: WorkspaceId) -> LoginCandidate | None:
        statement = (
            select(Account, WorkspaceMember, Workspace)
            .join(WorkspaceMember, WorkspaceMember.account_id == Account.id)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(Account.id == account_id, WorkspaceMember.workspace_id == workspace_id)
        )
        with self._sessions() as session:
            row = session.execute(statement).first()
            return _candidate(*row) if row else None

    def record_login(self, account_id: AccountId, at: datetime) -> None:
        with self._sessions.begin() as session:
            session.execute(update(Account).where(Account.id == account_id).values(last_login_at=at))

    def rename_account(self, account_id: AccountId, name: str) -> None:
        with self._sessions.begin() as session:
            session.execute(update(Account).where(Account.id == account_id).values(name=name))

    def change_password(self, account_id: AccountId, password_hash: str) -> int:
        statement = (
            update(Account)
            .where(Account.id == account_id)
            .values(password_hash=password_hash, session_version=Account.session_version + 1)
            .returning(Account.session_version)
        )
        with self._sessions.begin() as session:
            return session.execute(statement).scalar_one()

    def rename_workspace(self, workspace_id: WorkspaceId, name: str) -> None:
        with self._sessions.begin() as session:
            session.execute(update(Workspace).where(Workspace.id == workspace_id).values(name=name))

    def list_members(self, workspace_id: WorkspaceId) -> list[MemberRecord]:
        statement = (
            select(Account, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.account_id == Account.id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at)
        )
        with self._sessions() as session:
            return [
                MemberRecord(account=_account_record(account), role=member.role, joined_at=member.created_at)
                for account, member in session.execute(statement)
            ]

    def add_member(self, workspace_id: WorkspaceId, account: NewAccount, role: WorkspaceRole) -> MemberRecord:
        try:
            with self._sessions.begin() as session:
                row = Account(email=account.email, name=account.name, password_hash=account.password_hash)
                session.add(row)
                session.flush()
                member = WorkspaceMember(workspace_id=workspace_id, account_id=row.id, role=role)
                session.add(member)
                session.flush()
                record = MemberRecord(account=_account_record(row), role=role, joined_at=member.created_at)
        except IntegrityError as error:
            raise EmailTakenError from error
        return record

    def create_workspace(self, name: str, owner: NewAccount) -> WorkspaceId:
        try:
            with self._sessions.begin() as session:
                workspace = Workspace(name=name)
                account = Account(email=owner.email, name=owner.name, password_hash=owner.password_hash)
                session.add_all([workspace, account])
                session.flush()
                session.add(WorkspaceMember(workspace_id=workspace.id, account_id=account.id, role=WorkspaceRole.OWNER))
                workspace_id = WorkspaceId(workspace.id)
        except IntegrityError as error:
            raise EmailTakenError from error
        return workspace_id

    def remove_member(self, workspace_id: WorkspaceId, account_id: AccountId) -> None:
        """Deletes the account only when it is a non-owner member of this workspace (checked in the same statement)."""
        with self._sessions.begin() as session:
            membership = select(WorkspaceMember.account_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.account_id == account_id,
                WorkspaceMember.role != WorkspaceRole.OWNER,
            )
            result = cast(CursorResult[Any], session.execute(delete(Account).where(Account.id.in_(membership))))
            if result.rowcount == 0:
                raise MemberNotFoundError
