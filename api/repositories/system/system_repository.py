"""SQL implementation of the system admin's ports. These statements cross workspaces on purpose."""

from collections.abc import Mapping
from datetime import datetime
from itertools import starmap
from typing import Any

from sqlalchemy import ColumnElement, ScalarSelect, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from models import Account, App, Document, KnowledgeBase, SystemSetting, UploadedFile, Workspace, WorkspaceMember
from services.system.contracts import WorkspacePage, WorkspaceSummary


class SqlSystemSettingStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def read(self, section: str) -> Mapping[str, Any] | None:
        with self._sessions() as session:
            return session.scalar(select(SystemSetting.value).where(SystemSetting.section == section))

    def write(self, section: str, value: Mapping[str, Any], by: AccountId) -> None:
        now = utcnow()
        row = SystemSetting(section=section, value=dict(value), updated_by=by)
        statement = insert(SystemSetting).values(
            id=row.id, section=section, value=row.value, updated_by=by, created_at=now, updated_at=now
        )
        statement = statement.on_conflict_do_update(
            index_elements=[SystemSetting.section],
            set_={"value": statement.excluded.value, "updated_by": by, "updated_at": now},
        )
        with self._sessions.begin() as session:
            session.execute(statement)


def _count(model: Any, *where: ColumnElement[bool]) -> ScalarSelect[int]:
    return (
        select(func.count())
        .select_from(model)
        .where(model.workspace_id == Workspace.id, *where)
        .correlate(Workspace)
        .scalar_subquery()
    )


class SqlWorkspaceDirectory:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, search: str, limit: int, offset: int) -> WorkspacePage:
        matches = (
            select(Workspace, Account)
            .join(
                WorkspaceMember,
                (WorkspaceMember.workspace_id == Workspace.id) & (WorkspaceMember.role == WorkspaceRole.OWNER),
            )
            .join(Account, Account.id == WorkspaceMember.account_id)
        )
        # What the Setup Agent installs for itself is not the workspace's doing, so it is not counted.
        if search:
            columns = (Workspace.name, Account.name, Account.email)
            matches = matches.where(or_(*(column.icontains(search, autoescape=True) for column in columns)))
        managed = select(KnowledgeBase.id).where(KnowledgeBase.managed.is_not(None))
        stored = (
            select(func.coalesce(func.sum(UploadedFile.size_bytes), 0))
            .where(
                UploadedFile.workspace_id == Workspace.id,
                ~exists().where(Document.file_id == UploadedFile.id, Document.knowledge_base_id.in_(managed)),
            )
            .correlate(Workspace)
            .scalar_subquery()
        )
        page = (
            matches.add_columns(
                _count(WorkspaceMember),
                _count(App, App.managed.is_(None)),
                _count(KnowledgeBase, KnowledgeBase.managed.is_(None)),
                _count(Document, Document.knowledge_base_id.not_in(managed)),
                stored,
            )
            .order_by(Workspace.created_at.desc(), Workspace.id)
            .limit(limit)
            .offset(offset)
        )
        with self._sessions() as session:
            total = session.scalar(select(func.count()).select_from(matches.subquery())) or 0
            rows = session.execute(page).all()
            return WorkspacePage(tuple(starmap(_summary, rows)), total)

    def set_locked(self, workspace_id: WorkspaceId, at: datetime | None) -> bool:
        locked_at = None if at is None else func.coalesce(Workspace.locked_at, at)
        statement = (
            update(Workspace).where(Workspace.id == workspace_id).values(locked_at=locked_at).returning(Workspace.id)
        )
        with self._sessions.begin() as session:
            return session.execute(statement).first() is not None


def _summary(workspace: Workspace, owner: Account, *counts: int) -> WorkspaceSummary:
    members, agents, knowledge_bases, documents, stored_bytes = counts
    return WorkspaceSummary(
        id=WorkspaceId(workspace.id),
        name=workspace.name,
        owner_name=owner.name,
        owner_email=owner.email,
        created_at=workspace.created_at,
        last_sign_in_at=owner.last_login_at,
        locked_at=workspace.locked_at,
        members=members,
        agents=agents,
        knowledge_bases=knowledge_bases,
        documents=documents,
        stored_bytes=int(stored_bytes),
    )
