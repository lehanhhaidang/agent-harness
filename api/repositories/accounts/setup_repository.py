"""SQL implementation of `SetupStore`."""

from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.accounts import WorkspaceRole
from libs.caller import WorkspaceId
from models import Account, SetupState, Workspace, WorkspaceMember
from services.accounts.contracts import NewAccount, SetupAlreadyDoneError


class SqlSetupStore:
    """Setup runs in one transaction. The unique `setup_state.singleton_key` makes the race-loser fail."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def is_setup_done(self) -> bool:
        with self._sessions() as session:
            return bool(session.scalar(select(exists().where(SetupState.id.is_not(None)))))

    def complete_setup(self, workspace_name: str, owner: NewAccount, completed_at: datetime) -> WorkspaceId:
        try:
            with self._sessions.begin() as session:
                workspace = Workspace(name=workspace_name)
                account = Account(
                    email=owner.email, name=owner.name, password_hash=owner.password_hash, is_system_admin=True
                )
                session.add_all([workspace, account])
                session.flush()
                session.add_all(
                    [
                        WorkspaceMember(workspace_id=workspace.id, account_id=account.id, role=WorkspaceRole.OWNER),
                        SetupState(workspace_id=workspace.id, completed_at=completed_at),
                    ]
                )
                workspace_id = WorkspaceId(workspace.id)
        except IntegrityError as error:
            raise SetupAlreadyDoneError from error
        return workspace_id
