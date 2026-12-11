"""SQL implementation of `ReadinessSource`: one read of everything an app's readiness depends on."""

from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import HIDDEN_DEPLOYMENT_KINDS, DeploymentKind
from enums.knowledge import DocumentStatus
from libs.caller import AppId, WorkspaceId
from models import (
    App,
    AppKnowledgeBase,
    AppRole,
    Deployment,
    DeploymentApiKey,
    DeploymentApiKeyRole,
    DeploymentRoleMapping,
    DeploymentSigningKey,
    Document,
    KnowledgeBase,
    KnowledgeBaseRole,
    ProviderCredential,
)
from services.apps.contracts import AppNotFoundError
from services.readiness.contracts import AppState, DeploymentState, KnowledgeState, RoleState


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
            return AppState(
                app_id=app_id,
                model_provider=app.model_provider,
                model_name=app.model_name,
                configured_providers=providers,
                roles=_roles(session, workspace_id, app_id),
                knowledge=_knowledge(session, workspace_id, app_id),
                deployments=_deployments(session, workspace_id, app_id),
            )


def _roles(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> tuple[RoleState, ...]:
    rows = session.scalars(
        select(AppRole)
        .where(AppRole.workspace_id == workspace_id, AppRole.app_id == app_id)
        .order_by(AppRole.created_at)
    )
    return tuple(
        RoleState(
            id=str(row.id),
            name=row.name,
            model_provider=row.model_provider,
            model_name=row.model_name,
            published=row.published_version is not None,
        )
        for row in rows
    )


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
        readers = frozenset(
            str(role_id)
            for role_id in session.scalars(
                select(KnowledgeBaseRole.role_id).where(
                    KnowledgeBaseRole.workspace_id == workspace_id, KnowledgeBaseRole.knowledge_base_id == kb_id
                )
            )
        )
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
        result.append(KnowledgeState(id=str(kb_id), name=name, reader_role_ids=readers, indexed=indexed))
    return tuple(result)


def _deployments(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> tuple[DeploymentState, ...]:
    rows = list(
        session.scalars(
            select(Deployment)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.app_id == app_id,
                Deployment.kind.not_in(HIDDEN_DEPLOYMENT_KINDS),
            )
            .order_by(Deployment.created_at)
        )
    )
    other_console_active = bool(
        session.scalar(
            select(
                exists().where(
                    Deployment.workspace_id == workspace_id,
                    Deployment.app_id != app_id,
                    Deployment.kind == DeploymentKind.CONSOLE,
                    Deployment.enabled.is_(True),
                )
            )
        )
    )
    return tuple(_deployment_state(session, workspace_id, row, other_console_active) for row in rows)


def _deployment_state(
    session: Session, workspace_id: WorkspaceId, row: Deployment, other_console_active: bool
) -> DeploymentState:
    mapped = set(
        session.scalars(
            select(DeploymentRoleMapping.role_id).where(
                DeploymentRoleMapping.workspace_id == workspace_id, DeploymentRoleMapping.deployment_id == row.id
            )
        )
    )
    key_roles = set(
        session.scalars(
            select(DeploymentApiKeyRole.role_id)
            .join(DeploymentApiKey, DeploymentApiKey.id == DeploymentApiKeyRole.api_key_id)
            .where(DeploymentApiKey.workspace_id == workspace_id, DeploymentApiKey.deployment_id == row.id)
        )
    )
    anonymous: set[UUID] = {row.anonymous_role_id} if row.anonymous_enabled and row.anonymous_role_id else set()
    signing_keys = session.scalar(
        select(func.count()).where(
            DeploymentSigningKey.workspace_id == workspace_id, DeploymentSigningKey.deployment_id == row.id
        )
    )
    needs_origin = row.kind is DeploymentKind.WIDGET
    return DeploymentState(
        id=str(row.id),
        name=row.name,
        kind=row.kind,
        enabled=row.enabled,
        role_ids=frozenset(str(role_id) for role_id in mapped | key_roles | anonymous),
        anonymous_ready=bool(anonymous) and (bool(row.allowed_origins) or not needs_origin),
        host_sign_in=bool(signing_keys) or bool(row.jwks_url),
        replaced=row.kind is DeploymentKind.CONSOLE and not row.enabled and other_console_active,
    )
