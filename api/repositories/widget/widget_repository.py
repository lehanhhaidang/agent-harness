"""SQL implementations of `PublicAppDirectory` and `EndUserStore`.

`find_by_code` is the one read not scoped by workspace: the deployment code is
public and globally unique, and the result carries the app's workspace and the
deployment's id, which scope everything after admission.
"""

from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.appearance import appearance_from_dict
from enums.deployments import DeploymentKind, StandaloneAccessMode
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from libs.clock import utcnow
from models import App, Deployment, DeploymentSigningKey
from models.end_users import EndUser
from repositories.workspace_access import workspace_open
from services.widget.contracts import EmbedSettings, EndUserTarget, PublicApp, StandaloneInfo


class SqlPublicAppDirectory:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def find_by_code(self, app_code: str) -> PublicApp | None:
        statement = (
            select(Deployment, App)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
            .where(
                Deployment.code == app_code,
                Deployment.kind == DeploymentKind.WIDGET,
                Deployment.enabled.is_(True),
                workspace_open(Deployment.workspace_id),
            )
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            if found is None:
                return None
            deployment, app = found
            return _public_app(session, deployment, app)

    def find_api_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> PublicApp | None:
        statement = (
            select(Deployment, App)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.id == deployment_id,
                Deployment.kind == DeploymentKind.API,
                Deployment.enabled.is_(True),
                workspace_open(Deployment.workspace_id),
            )
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            if found is None:
                return None
            deployment, app = found
            return _public_app(session, deployment, app)

    def find_embed_by_code(self, app_code: str) -> EmbedSettings | None:
        statement = select(Deployment).where(
            Deployment.code == app_code,
            Deployment.kind.in_((DeploymentKind.WIDGET, DeploymentKind.CONSOLE, DeploymentKind.PLAYGROUND)),
            Deployment.enabled.is_(True),
            workspace_open(Deployment.workspace_id),
        )
        with self._sessions() as session:
            deployment = session.scalar(statement)
            if deployment is None:
                return None
            if deployment.kind in {DeploymentKind.CONSOLE, DeploymentKind.PLAYGROUND}:
                return EmbedSettings(
                    allowed_origins=(),
                    anonymous_enabled=False,
                    host_sign_in=False,
                    allow_same_origin=True,
                    console_sign_in=True,
                    history_enabled=deployment.history_enabled,
                    appearance=appearance_from_dict(deployment.appearance),
                )
            has_static_key = bool(
                session.scalar(
                    select(
                        exists().where(
                            DeploymentSigningKey.workspace_id == deployment.workspace_id,
                            DeploymentSigningKey.deployment_id == deployment.id,
                        )
                    )
                )
            )
            return EmbedSettings(
                allowed_origins=tuple(deployment.allowed_origins),
                anonymous_enabled=deployment.anonymous_enabled,
                host_sign_in=bool(has_static_key or deployment.jwks_url),
                allow_same_origin=False,
                console_sign_in=False,
                history_enabled=deployment.history_enabled,
                appearance=appearance_from_dict(deployment.appearance),
            )

    def find_standalone_by_code(self, code: str) -> StandaloneInfo | None:
        statement = (
            select(Deployment, App)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
            .where(
                Deployment.code == code,
                Deployment.kind == DeploymentKind.STANDALONE,
                Deployment.enabled.is_(True),
                workspace_open(Deployment.workspace_id),
            )
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            if found is None:
                return None
            deployment, app = found
            mode = StandaloneAccessMode.PUBLIC if deployment.anonymous_enabled else StandaloneAccessMode.PRIVATE
            return StandaloneInfo(
                workspace_id=WorkspaceId(app.workspace_id),
                app_id=AppId(app.id),
                deployment_id=DeploymentId(deployment.id),
                app_name=app.name,
                deployment_name=deployment.name,
                access_mode=mode,
                history_enabled=deployment.history_enabled,
                appearance=appearance_from_dict(deployment.appearance),
            )


class SqlEndUserStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert(self, app: EndUserTarget, subject: str, is_anonymous: bool) -> EndUserId:
        existing = self._touch(app, subject)
        if existing is not None:
            return existing
        try:
            with self._sessions.begin() as session:
                row = EndUser(
                    workspace_id=app.workspace_id,
                    app_id=app.app_id,
                    deployment_id=app.deployment_id,
                    subject=subject,
                    is_anonymous=is_anonymous,
                    last_seen_at=utcnow(),
                )
                session.add(row)
                session.flush()
                return EndUserId(row.id)
        except IntegrityError:
            winner = self._touch(app, subject)
            if winner is None:
                raise
            return winner

    def _touch(self, app: EndUserTarget, subject: str) -> EndUserId | None:
        """Update `last_seen_at` of an existing end user on this deployment and return its id, or None."""
        lookup = select(EndUser.id).where(
            EndUser.workspace_id == app.workspace_id,
            EndUser.deployment_id == app.deployment_id,
            EndUser.subject == subject,
        )
        with self._sessions.begin() as session:
            found = session.scalar(lookup)
            if found is None:
                return None
            session.execute(
                update(EndUser)
                .where(EndUser.workspace_id == app.workspace_id, EndUser.id == found)
                .values(last_seen_at=utcnow())
            )
        return EndUserId(found)


def _public_app(session: Session, deployment: Deployment, app: App) -> PublicApp:
    key_rows = session.execute(
        select(DeploymentSigningKey.kid, DeploymentSigningKey.public_jwk).where(
            DeploymentSigningKey.workspace_id == app.workspace_id,
            DeploymentSigningKey.deployment_id == deployment.id,
        )
    ).all()
    return PublicApp(
        workspace_id=WorkspaceId(app.workspace_id),
        app_id=AppId(app.id),
        deployment_id=DeploymentId(deployment.id),
        site_key=deployment.site_key or "",
        anonymous_enabled=deployment.anonymous_enabled,
        jwt_issuer=deployment.jwt_issuer,
        jwt_audience=deployment.jwt_audience,
        jwks_url=deployment.jwks_url,
        allowed_origins=tuple(deployment.allowed_origins),
        signing_keys={kid: dict(jwk) for kid, jwk in key_rows},
    )
