"""Counts what a workspace holds and refuses additions over its limits.

`require_room` runs in the transaction that adds the row, so parallel requests cannot pass a limit together.
"""

from uuid import UUID

from sqlalchemy import ColumnElement, ScalarSelect, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import InstrumentedAttribute, Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import (
    App,
    Document,
    KnowledgeBase,
    SystemSetting,
    UploadedFile,
    WorkflowFile,
    Workspace,
    WorkspaceModelUsage,
    WorkspaceQuota,
)
from services.managed_models.service import month_of
from services.quotas.contracts import (
    BYTES_PER_MB,
    AgentQuotaReachedError,
    DocumentQuotaReachedError,
    KnowledgeBaseQuotaReachedError,
    QuotaDefaults,
    StorageQuotaReachedError,
    WorkspaceQuotas,
    WorkspaceUsage,
)
from services.system.settings import LIMITS, parse_limits

WorkspaceRef = InstrumentedAttribute[UUID] | WorkspaceId
"""A workspace's id, or `Workspace.id` to count inside a statement over workspaces."""

FIELDS = tuple(WorkspaceQuotas.model_fields)


def _managed_bases() -> ColumnElement[bool]:
    return Document.knowledge_base_id.in_(select(KnowledgeBase.id).where(KnowledgeBase.managed.is_not(None)))


def _rows(model: type[App | KnowledgeBase | Document], *where: ColumnElement[bool]) -> ScalarSelect[int]:
    return select(func.count()).select_from(model).where(*where).correlate(Workspace).scalar_subquery()


def count_agents(workspace: WorkspaceRef) -> ScalarSelect[int]:
    return _rows(App, App.workspace_id == workspace, App.managed.is_(None))


def count_knowledge_bases(workspace: WorkspaceRef) -> ScalarSelect[int]:
    return _rows(KnowledgeBase, KnowledgeBase.workspace_id == workspace, KnowledgeBase.managed.is_(None))


def count_documents(workspace: WorkspaceRef) -> ScalarSelect[int]:
    return _rows(Document, Document.workspace_id == workspace, ~_managed_bases())


def stored_bytes(workspace: WorkspaceRef) -> ColumnElement[int]:
    """Uploaded files, also those no document uses yet, and files of workflows."""
    uploads = (
        select(func.coalesce(func.sum(UploadedFile.size_bytes), 0))
        .where(
            UploadedFile.workspace_id == workspace,
            ~exists().where(Document.file_id == UploadedFile.id, _managed_bases()),
        )
        .correlate(Workspace)
        .scalar_subquery()
    )
    workflow_files = (
        select(func.coalesce(func.sum(WorkflowFile.size), 0))
        .where(WorkflowFile.workspace_id == workspace)
        .correlate(Workspace)
        .scalar_subquery()
    )
    return uploads + workflow_files


def quotas_in_force(session: Session, workspace_id: WorkspaceId) -> QuotaDefaults:
    return _own(session, workspace_id).over(_defaults(session))


def require_room(  # noqa: PLR0913 - one keyword per kind of thing that is limited
    session: Session,
    workspace_id: WorkspaceId,
    *,
    agents: int = 0,
    knowledge_bases: int = 0,
    documents: int = 0,
    storage_bytes: int = 0,
) -> None:
    """Refuse an addition over the workspace's limits. Call it before adding the rows.

    Concurrency: additions under a limit lock the workspace row until commit, so they are counted one by one.
    Raises a `QuotaReachedError`.
    """
    limits = quotas_in_force(session, workspace_id)
    checks = [
        (adding, limit, count, error)
        for adding, limit, count, error in (
            (agents, limits.agents, count_agents, AgentQuotaReachedError),
            (knowledge_bases, limits.knowledge_bases, count_knowledge_bases, KnowledgeBaseQuotaReachedError),
            (documents, limits.documents, count_documents, DocumentQuotaReachedError),
            (storage_bytes, limits.storage_mb * BYTES_PER_MB, stored_bytes, StorageQuotaReachedError),
        )
        if adding and limit
    ]
    if not checks:
        return
    session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True))
    for adding, limit, count, error in checks:
        if int(session.scalar(select(count(workspace_id))) or 0) + adding > limit:
            raise error


def _defaults(session: Session) -> QuotaDefaults:
    return parse_limits(session.scalar(select(SystemSetting.value).where(SystemSetting.section == LIMITS))).quotas


def _own(session: Session, workspace_id: WorkspaceId) -> WorkspaceQuotas:
    row = session.scalar(select(WorkspaceQuota).where(WorkspaceQuota.workspace_id == workspace_id))
    return WorkspaceQuotas(**{name: getattr(row, name) for name in FIELDS}) if row else WorkspaceQuotas()


class SqlQuotaStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def workspace_name(self, workspace_id: WorkspaceId) -> str | None:
        with self._sessions() as session:
            return session.scalar(select(Workspace.name).where(Workspace.id == workspace_id))

    def defaults(self) -> QuotaDefaults:
        with self._sessions() as session:
            return _defaults(session)

    def own(self, workspace_id: WorkspaceId) -> WorkspaceQuotas:
        with self._sessions() as session:
            return _own(session, workspace_id)

    def save(self, workspace_id: WorkspaceId, quotas: WorkspaceQuotas) -> None:
        now, values = utcnow(), quotas.model_dump()
        row = WorkspaceQuota(workspace_id=workspace_id)
        statement = insert(WorkspaceQuota).values(
            id=row.id, workspace_id=workspace_id, created_at=now, updated_at=now, **values
        )
        statement = statement.on_conflict_do_update(
            index_elements=[WorkspaceQuota.workspace_id], set_={**values, "updated_at": now}
        )
        with self._sessions.begin() as session:
            session.execute(statement)

    def usage(self, workspace_id: WorkspaceId) -> WorkspaceUsage:
        tokens = (
            select(func.coalesce(func.sum(WorkspaceModelUsage.input_tokens + WorkspaceModelUsage.output_tokens), 0))
            .where(WorkspaceModelUsage.workspace_id == workspace_id, WorkspaceModelUsage.month == month_of(utcnow()))
            .scalar_subquery()
        )
        counts = (count_agents, count_knowledge_bases, count_documents, stored_bytes)
        with self._sessions() as session:
            row = session.execute(select(*(count(workspace_id) for count in counts), tokens)).one()
        return WorkspaceUsage(*(int(value) for value in row))
