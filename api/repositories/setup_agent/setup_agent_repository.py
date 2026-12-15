"""SQL implementation of `SetupAgentStore` (spec P4-03): the managed app, its role, and its guide knowledge base."""

from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, sessionmaker

from domain.appearance import DeploymentAppearance, appearance_to_dict
from enums.deployments import DeploymentKind
from libs.caller import AppId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, Deployment, Document, KnowledgeBase, UploadedFile, Workspace
from repositories.knowledge.knowledge_repository import _columns
from services.apps.contracts import ModelChoice
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, KnowledgeBaseSettings
from services.setup_agent.contracts import (
    APP_NAME,
    GUIDE_NAME,
    MANAGED_APP,
    MANAGED_GUIDE,
    ROLE_NAME,
    GuideDocument,
    SetupAgentState,
)


class SqlSetupAgentStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def workspaces(self) -> list[WorkspaceId]:
        with self._sessions() as session:
            return [WorkspaceId(w) for w in session.scalars(select(Workspace.id).order_by(Workspace.created_at))]

    def state(self, workspace_id: WorkspaceId) -> SetupAgentState | None:
        with self._sessions() as session:
            app = _app(session, workspace_id)
            if app is None:
                return None
            role_id = session.scalar(select(AppRole.id).where(AppRole.app_id == app.id, AppRole.name == ROLE_NAME))
            if role_id is None:
                return None
            enabled = session.scalar(
                select(Deployment.enabled).where(Deployment.app_id == app.id, Deployment.kind == DeploymentKind.CONSOLE)
            )
            return SetupAgentState(
                app_id=AppId(app.id),
                role_id=RoleId(role_id),
                guide_id=_guide_id(session, workspace_id),
                version=app.managed_version,
                enabled=bool(enabled),
                model=ModelChoice(provider=app.model_provider, model=app.model_name),
            )

    def ensure_app(self, workspace_id: WorkspaceId, default_model: ModelChoice) -> tuple[AppId, RoleId]:
        with self._sessions.begin() as session:
            session.scalar(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
            app = _app(session, workspace_id)
            if app is None:
                app = App(
                    workspace_id=workspace_id,
                    name=APP_NAME,
                    model_provider=default_model.provider,
                    model_name=default_model.model,
                    managed=MANAGED_APP,
                )
                session.add(app)
                session.flush()
            role_id = session.scalar(select(AppRole.id).where(AppRole.app_id == app.id, AppRole.name == ROLE_NAME))
            if role_id is None:
                role = AppRole(workspace_id=workspace_id, app_id=app.id, name=ROLE_NAME)
                session.add(role)
                session.flush()
                role_id = role.id
            return AppId(app.id), RoleId(role_id)

    def ensure_guide(self, workspace_id: WorkspaceId) -> KnowledgeBaseId:
        with self._sessions.begin() as session:
            session.scalar(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
            found = _guide_id(session, workspace_id)
            if found is not None:
                return found
            guide = KnowledgeBase(
                workspace_id=workspace_id, **_columns(KnowledgeBaseSettings(name=GUIDE_NAME)), managed=MANAGED_GUIDE
            )
            session.add(guide)
            session.flush()
            return KnowledgeBaseId(guide.id)

    def guide_documents(self, workspace_id: WorkspaceId, guide_id: KnowledgeBaseId) -> tuple[GuideDocument, ...]:
        statement = (
            select(Document.id, Document.name, UploadedFile.content_hash)
            .join(UploadedFile, UploadedFile.id == Document.file_id)
            .where(Document.workspace_id == workspace_id, Document.knowledge_base_id == guide_id)
            .order_by(Document.position)
        )
        with self._sessions() as session:
            return tuple(GuideDocument(DocumentId(i), name, digest) for i, name, digest in session.execute(statement))

    def set_model(self, workspace_id: WorkspaceId, model: ModelChoice) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(App)
                .where(App.workspace_id == workspace_id, App.managed == MANAGED_APP)
                .values(model_provider=model.provider, model_name=model.model, updated_at=utcnow())
            )

    def set_appearance(self, workspace_id: WorkspaceId, appearance: DeploymentAppearance) -> None:
        managed = select(App.id).where(App.workspace_id == workspace_id, App.managed == MANAGED_APP)
        with self._sessions.begin() as session:
            session.execute(
                update(Deployment)
                .where(
                    Deployment.workspace_id == workspace_id,
                    Deployment.kind == DeploymentKind.CONSOLE,
                    Deployment.app_id.in_(managed),
                )
                .values(appearance=appearance_to_dict(appearance), updated_at=utcnow())
            )

    def finish_install(self, workspace_id: WorkspaceId, version: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(App)
                .where(App.workspace_id == workspace_id, App.managed == MANAGED_APP)
                .values(managed_version=version, updated_at=utcnow())
            )

    def hides(self, kind: str, resource_id: UUID) -> bool:
        managed_app = App.managed.is_not(None)
        conditions = {
            "app": exists().where(App.id == resource_id, managed_app),
            "role": exists().where(AppRole.id == resource_id, AppRole.app_id == App.id, managed_app),
            "deployment": exists().where(Deployment.id == resource_id, Deployment.app_id == App.id, managed_app),
            "kb": exists().where(KnowledgeBase.id == resource_id, KnowledgeBase.managed.is_not(None)),
        }
        condition = conditions.get(kind)
        if condition is None:
            return False
        with self._sessions() as session:
            return bool(session.scalar(select(condition)))


def _app(session: Session, workspace_id: WorkspaceId) -> App | None:
    return session.scalar(select(App).where(App.workspace_id == workspace_id, App.managed == MANAGED_APP))


def _guide_id(session: Session, workspace_id: WorkspaceId) -> KnowledgeBaseId | None:
    found = session.scalar(
        select(KnowledgeBase.id).where(
            KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.managed == MANAGED_GUIDE
        )
    )
    return None if found is None else KnowledgeBaseId(found)
