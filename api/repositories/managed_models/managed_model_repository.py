"""SQL implementation of `SystemModelStore`."""

from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from itertools import starmap
from typing import Any

from sqlalchemy import Select, and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.providers import ManagedModelUseKind
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import (
    App,
    AppRetrievalSettings,
    KnowledgeBase,
    KnowledgeGraph,
    SystemCredential,
    Workflow,
    WorkflowVersion,
    Workspace,
    WorkspaceManagedModel,
    WorkspaceModelUsage,
    WorkspaceQuota,
)
from services.managed_models.contracts import (
    ManagedCall,
    ManagedModelId,
    ManagedModelRecord,
    ManagedModelUse,
    ModelTokens,
    ModelUpstream,
    MonthlyTokens,
    NewManagedModel,
    SystemCredentialId,
    SystemCredentialRecord,
)
from services.providers.contracts import MANAGED_PROVIDER
from services.system.contracts import NameTakenError, SystemCredentialInUseError, SystemCredentialNotFoundError
from services.workflows.agents import MANAGED_WORKFLOW_AGENT


def _model(row: WorkspaceManagedModel, credential: SystemCredential) -> ManagedModelRecord:
    return ManagedModelRecord(
        id=ManagedModelId(row.id),
        alias=row.alias,
        kind=row.kind,
        credential_id=SystemCredentialId(credential.id),
        credential_label=credential.label,
        provider=credential.provider,
        upstream_model=row.upstream_model,
    )


class SqlSystemModelStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    # ---------- running models ----------

    def models(self, workspace_id: WorkspaceId) -> list[ManagedModelRecord]:
        statement = (
            select(WorkspaceManagedModel, SystemCredential)
            .join(SystemCredential, SystemCredential.id == WorkspaceManagedModel.system_credential_id)
            .where(WorkspaceManagedModel.workspace_id == workspace_id)
            .order_by(WorkspaceManagedModel.alias)
        )
        with self._sessions() as session:
            return list(starmap(_model, session.execute(statement)))

    def find(self, workspace_id: WorkspaceId, alias: str) -> tuple[ManagedModelRecord, str] | None:
        statement = (
            select(WorkspaceManagedModel, SystemCredential)
            .join(SystemCredential, SystemCredential.id == WorkspaceManagedModel.system_credential_id)
            .where(WorkspaceManagedModel.workspace_id == workspace_id, WorkspaceManagedModel.alias == alias)
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            return (_model(*found), found[1].encrypted_values) if found else None

    def tokens(self, workspace_id: WorkspaceId, month: date) -> MonthlyTokens:
        used = select(
            func.coalesce(func.sum(WorkspaceModelUsage.input_tokens + WorkspaceModelUsage.output_tokens), 0)
        ).where(WorkspaceModelUsage.workspace_id == workspace_id, WorkspaceModelUsage.month == month)
        limit = select(WorkspaceQuota.monthly_tokens).where(WorkspaceQuota.workspace_id == workspace_id)
        with self._sessions() as session:
            return MonthlyTokens(used=int(session.scalar(used) or 0), limit=session.scalar(limit))

    def add_tokens(self, call: ManagedCall, month: date, input_tokens: int, output_tokens: int) -> None:
        """Added in the database, so calls that end together all count."""
        now = utcnow()
        row = WorkspaceModelUsage(
            workspace_id=call.workspace_id,
            month=month,
            alias=call.alias,
            provider=call.provider,
            upstream_model=call.model,
        )
        statement = insert(WorkspaceModelUsage).values(
            id=row.id,
            workspace_id=call.workspace_id,
            month=month,
            alias=call.alias,
            provider=call.provider,
            upstream_model=call.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            created_at=now,
            updated_at=now,
        )
        table = WorkspaceModelUsage
        statement = statement.on_conflict_do_update(
            index_elements=[table.workspace_id, table.month, table.alias, table.provider, table.upstream_model],
            set_={
                "input_tokens": table.input_tokens + statement.excluded.input_tokens,
                "output_tokens": table.output_tokens + statement.excluded.output_tokens,
                "updated_at": now,
            },
        )
        with self._sessions.begin() as session:
            session.execute(statement)

    # ---------- keys ----------

    def credentials(self) -> list[SystemCredentialRecord]:
        with self._sessions() as session:
            return list(starmap(_credential, session.execute(_with_counts())))

    def credential(self, credential_id: SystemCredentialId) -> SystemCredentialRecord:
        with self._sessions() as session:
            found = session.execute(_with_counts().where(SystemCredential.id == credential_id)).first()
            if found is None:
                raise SystemCredentialNotFoundError
            return _credential(*found)

    def save_credential(self, record: SystemCredentialRecord) -> None:
        now = utcnow()
        values = {"label": record.label, "encrypted_values": record.encrypted_values, "updated_at": now}
        statement = insert(SystemCredential).values(id=record.id, provider=record.provider, created_at=now, **values)
        try:
            with self._sessions.begin() as session:
                session.execute(statement.on_conflict_do_update(index_elements=[SystemCredential.id], set_=values))
        except IntegrityError as error:
            raise NameTakenError from error

    def delete_credential(self, credential_id: SystemCredentialId) -> None:
        statement = delete(SystemCredential).where(SystemCredential.id == credential_id).returning(SystemCredential.id)
        try:
            with self._sessions.begin() as session:
                if session.execute(statement).first() is None:
                    raise SystemCredentialNotFoundError
        except IntegrityError as error:
            raise SystemCredentialInUseError from error

    # ---------- a workspace's models ----------

    def workspace_name(self, workspace_id: WorkspaceId) -> str | None:
        with self._sessions() as session:
            return session.scalar(select(Workspace.name).where(Workspace.id == workspace_id))

    def add_model(self, workspace_id: WorkspaceId, model: NewManagedModel) -> None:
        try:
            with self._sessions.begin() as session:
                session.add(
                    WorkspaceManagedModel(
                        workspace_id=workspace_id,
                        alias=model.alias,
                        kind=model.kind,
                        system_credential_id=model.upstream.credential_id,
                        upstream_model=model.upstream.model,
                    )
                )
        except IntegrityError as error:
            raise NameTakenError from error

    def change_upstream(self, workspace_id: WorkspaceId, model_id: ManagedModelId, upstream: ModelUpstream) -> None:
        statement = (
            update(WorkspaceManagedModel)
            .where(WorkspaceManagedModel.workspace_id == workspace_id, WorkspaceManagedModel.id == model_id)
            .values(system_credential_id=upstream.credential_id, upstream_model=upstream.model, updated_at=utcnow())
        )
        with self._sessions.begin() as session:
            session.execute(statement)

    def remove_model(self, workspace_id: WorkspaceId, model_id: ManagedModelId) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(WorkspaceManagedModel).where(
                    WorkspaceManagedModel.workspace_id == workspace_id, WorkspaceManagedModel.id == model_id
                )
            )

    def uses(self, workspace_id: WorkspaceId, alias: str) -> tuple[ManagedModelUse, ...]:
        with self._sessions() as session:
            return (
                *_agents(session, workspace_id, alias),
                *_knowledge_bases(session, workspace_id, alias),
                *_workflows(session, workspace_id, alias),
            )

    def usage(self, workspace_id: WorkspaceId, month: date) -> list[ModelTokens]:
        statement = (
            select(WorkspaceModelUsage)
            .where(WorkspaceModelUsage.workspace_id == workspace_id, WorkspaceModelUsage.month == month)
            .order_by(WorkspaceModelUsage.alias)
        )
        with self._sessions() as session:
            return [
                ModelTokens(row.alias, row.provider, row.upstream_model, row.input_tokens, row.output_tokens)
                for row in session.scalars(statement)
            ]

    def set_token_limit(self, workspace_id: WorkspaceId, monthly_tokens: int | None) -> None:
        now = utcnow()
        row = WorkspaceQuota(workspace_id=workspace_id, monthly_tokens=monthly_tokens)
        statement = insert(WorkspaceQuota).values(
            id=row.id, workspace_id=workspace_id, monthly_tokens=monthly_tokens, created_at=now, updated_at=now
        )
        statement = statement.on_conflict_do_update(
            index_elements=[WorkspaceQuota.workspace_id], set_={"monthly_tokens": monthly_tokens, "updated_at": now}
        )
        with self._sessions.begin() as session:
            session.execute(statement)


def _with_counts() -> Select[SystemCredential, int]:
    count = (
        select(func.count())
        .where(WorkspaceManagedModel.system_credential_id == SystemCredential.id)
        .correlate(SystemCredential)
        .scalar_subquery()
    )
    return select(SystemCredential, count).order_by(SystemCredential.label)


def _credential(row: SystemCredential, models: int) -> SystemCredentialRecord:
    return SystemCredentialRecord(
        id=SystemCredentialId(row.id),
        provider=row.provider,
        label=row.label,
        encrypted_values=row.encrypted_values,
        models=models,
    )


def _agents(session: Session, workspace_id: WorkspaceId, alias: str) -> Iterator[ManagedModelUse]:
    """The hidden agents of workflows are left out: their workflow is listed."""
    statement = (
        select(App.id, App.name, App.model_provider, App.model_name, AppRetrievalSettings.settings)
        .outerjoin(AppRetrievalSettings, AppRetrievalSettings.app_id == App.id)
        .where(App.workspace_id == workspace_id, or_(App.managed.is_(None), App.managed != MANAGED_WORKFLOW_AGENT))
        .order_by(App.name)
    )
    for app_id, name, provider, model, retrieval in session.execute(statement):
        if (provider, model) == (MANAGED_PROVIDER, alias) or names_model(retrieval, alias):
            yield ManagedModelUse(ManagedModelUseKind.AGENT, app_id, name)


def _knowledge_bases(session: Session, workspace_id: WorkspaceId, alias: str) -> Iterator[ManagedModelUse]:
    statement = (
        select(KnowledgeBase, KnowledgeGraph.provider, KnowledgeGraph.model)
        .outerjoin(KnowledgeGraph, KnowledgeGraph.knowledge_base_id == KnowledgeBase.id)
        .where(KnowledgeBase.workspace_id == workspace_id)
        .order_by(KnowledgeBase.name)
    )
    wanted = (MANAGED_PROVIDER, alias)
    for base, graph_provider, graph_model in session.execute(statement):
        chosen = ((base.embedding_provider, base.embedding_model), (graph_provider, graph_model))
        if wanted in chosen or names_model(base.retrieval_settings, alias):
            yield ManagedModelUse(ManagedModelUseKind.KNOWLEDGE_BASE, base.id, base.name)


def _workflows(session: Session, workspace_id: WorkspaceId, alias: str) -> Iterator[ManagedModelUse]:
    statement = (
        select(Workflow.id, Workflow.name, Workflow.draft, WorkflowVersion.graph)
        .outerjoin(
            WorkflowVersion,
            and_(
                WorkflowVersion.workspace_id == Workflow.workspace_id,
                WorkflowVersion.workflow_id == Workflow.id,
                WorkflowVersion.version == Workflow.published_version,
            ),
        )
        .where(Workflow.workspace_id == workspace_id)
        .order_by(Workflow.name)
    )
    for workflow_id, name, draft, live in session.execute(statement):
        if names_model(draft, alias) or names_model(live, alias):
            yield ManagedModelUse(ManagedModelUseKind.WORKFLOW, workflow_id, name)


def names_model(value: Any, alias: str) -> bool:
    """Whether saved JSON pairs the harness provider with the alias, as `provider`/`model` or `rerank_provider`/..."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            is_harness = item == MANAGED_PROVIDER and str(key).endswith("provider")
            if is_harness and value.get(str(key).removesuffix("provider") + "model") == alias:
                return True
        return any(names_model(item, alias) for item in value.values())
    if isinstance(value, Sequence) and not isinstance(value, str | bytes):
        return any(names_model(item, alias) for item in value)
    return False
