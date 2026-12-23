"""SQL implementation of `ReadinessSource`: one read of everything an app's readiness depends on."""

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, sessionmaker

from enums.channels import ChannelConnectionState, ConnectionStatus
from enums.deployments import HIDDEN_DEPLOYMENT_KINDS, DeploymentKind
from enums.knowledge import DocumentStatus, RetrievalMode
from libs.caller import AppId, WorkspaceId
from models import (
    App,
    AppKnowledgeBase,
    AppRetrievalSettings,
    ChannelConnection,
    Deployment,
    DeploymentSigningKey,
    Document,
    KnowledgeBase,
    ProviderCredential,
    WorkspaceManagedModel,
)
from services.apps.contracts import AppNotFoundError
from services.providers.contracts import MANAGED_PROVIDER
from services.readiness.contracts import AppState, DeploymentState, KnowledgeState


class SqlReadinessSource:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def app_state(self, workspace_id: WorkspaceId, app_id: AppId) -> AppState:
        with self._sessions() as session:
            app = session.scalar(select(App).where(App.workspace_id == workspace_id, App.id == app_id))
            if app is None:
                raise AppNotFoundError
            providers = frozenset(
                session.scalars(
                    select(ProviderCredential.provider).where(ProviderCredential.workspace_id == workspace_id)
                )
            )
            if app.model_provider == MANAGED_PROVIDER and _lent(session, workspace_id, app.model_name):
                providers |= {MANAGED_PROVIDER}
            knowledge = _knowledge(session, workspace_id, app_id)
            retrieval_settings = session.scalar(
                select(AppRetrievalSettings.settings).where(
                    AppRetrievalSettings.workspace_id == workspace_id,
                    AppRetrievalSettings.app_id == app_id,
                )
            )
            agent_driven = bool(knowledge) and (
                (retrieval_settings or {}).get("retrieval_mode") == RetrievalMode.AGENT_DRIVEN.value
            )
            return AppState(
                app_id=app_id,
                model_provider=app.model_provider,
                model_name=app.model_name,
                configured_providers=providers,
                prompt_published=app.published_version is not None,
                knowledge=knowledge,
                deployments=_deployments(session, workspace_id, app_id),
                agent_driven_retrieval=agent_driven,
            )


def _lent(session: Session, workspace_id: WorkspaceId, model: str | None) -> bool:
    lent = exists().where(WorkspaceManagedModel.workspace_id == workspace_id, WorkspaceManagedModel.alias == model)
    return bool(session.scalar(select(lent)))


def _knowledge(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> tuple[KnowledgeState, ...]:
    bases = session.execute(
        select(KnowledgeBase.id, KnowledgeBase.name, KnowledgeBase.external_api_id)
        .join(
            AppKnowledgeBase,
            (AppKnowledgeBase.knowledge_base_id == KnowledgeBase.id)
            & (AppKnowledgeBase.workspace_id == KnowledgeBase.workspace_id),
        )
        .where(AppKnowledgeBase.workspace_id == workspace_id, AppKnowledgeBase.app_id == app_id)
        .order_by(KnowledgeBase.name)
    ).all()
    result = []
    for kb_id, name, external_api_id in bases:
        indexed = external_api_id is not None or bool(
            session.scalar(
                select(
                    exists().where(
                        Document.workspace_id == workspace_id,
                        Document.knowledge_base_id == kb_id,
                        Document.status == DocumentStatus.READY,
                    )
                )
            )
        )
        result.append(KnowledgeState(id=str(kb_id), name=name, indexed=indexed))
    return tuple(result)


def _deployments(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> tuple[DeploymentState, ...]:
    rows = list(
        session.scalars(
            select(Deployment)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.app_id == app_id,
                # The Admin UI's console belongs to the Setup Agent since P4-03: an app's old one is off and moot.
                Deployment.kind.not_in((*HIDDEN_DEPLOYMENT_KINDS, DeploymentKind.CONSOLE)),
            )
            .order_by(Deployment.created_at)
        )
    )
    return tuple(_deployment_state(session, workspace_id, row) for row in rows)


def _deployment_state(session: Session, workspace_id: WorkspaceId, row: Deployment) -> DeploymentState:
    signing_keys = session.scalar(
        select(func.count()).where(
            DeploymentSigningKey.workspace_id == workspace_id, DeploymentSigningKey.deployment_id == row.id
        )
    )
    needs_origin = row.kind is DeploymentKind.WIDGET
    broken = False
    if row.kind is DeploymentKind.CHANNEL:
        conn_status = (
            session.scalar(
                select(ChannelConnection.status).where(
                    ChannelConnection.workspace_id == workspace_id,
                    ChannelConnection.id == row.connection_id,
                )
            )
            if row.connection_id is not None
            else None
        )
        live_state = (row.channel_settings or {}).get("connection_state")
        broken = conn_status is not ConnectionStatus.WORKING or live_state == ChannelConnectionState.ERROR.value
    return DeploymentState(
        id=str(row.id),
        name=row.name,
        kind=row.kind,
        enabled=row.enabled,
        anonymous_ready=row.anonymous_enabled and (bool(row.allowed_origins) or not needs_origin),
        host_sign_in=bool(signing_keys) or bool(row.jwks_url),
        connection_broken=broken,
    )
