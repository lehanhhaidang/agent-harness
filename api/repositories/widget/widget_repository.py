"""SQL implementations of `PublicAppDirectory` and `EndUserStore`.

`find_by_code` is the one read not scoped by workspace: the deployment code is
public and globally unique, and the result carries the app's workspace and the
deployment's id, which scope everything after admission.
"""

from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.appearance import appearance_from_dict
from enums.deployments import DeploymentKind, StandaloneAccessMode
from libs.caller import AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, Deployment, DeploymentRoleMapping, DeploymentSigningKey
from models.end_users import EndUser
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
            has_anon_role = bool(
                deployment.anonymous_role_id
                and session.scalar(
                    select(
                        exists().where(
                            AppRole.workspace_id == deployment.workspace_id,
                            AppRole.app_id == deployment.app_id,
                            AppRole.id == deployment.anonymous_role_id,
                        )
                    )
                )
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
                anonymous_enabled=deployment.anonymous_enabled and has_anon_role,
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
            )
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            if found is None:
                return None
            deployment, app = found
            anon_role_name = (
                session.scalar(
                    select(AppRole.name).where(
                        AppRole.workspace_id == app.workspace_id,
                        AppRole.app_id == app.id,
                        AppRole.id == deployment.anonymous_role_id,
                    )
                )
                if deployment.anonymous_role_id
                else None
            )
            mode = StandaloneAccessMode.PUBLIC if deployment.anonymous_enabled else StandaloneAccessMode.PRIVATE
            return StandaloneInfo(
                workspace_id=WorkspaceId(app.workspace_id),
                app_id=AppId(app.id),
                deployment_id=DeploymentId(deployment.id),
                app_name=app.name,
                deployment_name=deployment.name,
                access_mode=mode,
                anonymous_role=anon_role_name,
                anonymous_role_id=RoleId(deployment.anonymous_role_id)
                if anon_role_name and deployment.anonymous_role_id
                else None,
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
    role_rows = session.execute(
        select(AppRole.name, AppRole.id)
        .where(AppRole.workspace_id == app.workspace_id, AppRole.app_id == app.id)
        .order_by(AppRole.created_at)
    ).all()
    role_ids = {name: RoleId(role_id) for name, role_id in role_rows}
    names_by_id: dict[UUID, str] = {role_id: name for name, role_id in role_rows}
    anonymous_role = names_by_id.get(deployment.anonymous_role_id) if deployment.anonymous_role_id else None
    key_rows = session.execute(
        select(DeploymentSigningKey.kid, DeploymentSigningKey.public_jwk).where(
            DeploymentSigningKey.workspace_id == app.workspace_id,
            DeploymentSigningKey.deployment_id == deployment.id,
        )
    ).all()
    mapping_rows = session.execute(
        select(DeploymentRoleMapping.external_role, DeploymentRoleMapping.role_id).where(
            DeploymentRoleMapping.workspace_id == app.workspace_id,
            DeploymentRoleMapping.deployment_id == deployment.id,
        )
    ).all()
    return PublicApp(
        workspace_id=WorkspaceId(app.workspace_id),
        app_id=AppId(app.id),
        deployment_id=DeploymentId(deployment.id),
        site_key=deployment.site_key or "",
        role_ids=role_ids,
        anonymous_enabled=deployment.anonymous_enabled,
        anonymous_role=anonymous_role,
        jwt_issuer=deployment.jwt_issuer,
        jwt_audience=deployment.jwt_audience,
        jwks_url=deployment.jwks_url,
        roles_claim=deployment.roles_claim,
        allowed_origins=tuple(deployment.allowed_origins),
        signing_keys={kid: dict(jwk) for kid, jwk in key_rows},
        role_match_mode=deployment.role_match_mode,
        role_mappings={ext: RoleId(role_id) for ext, role_id in mapping_rows},
    )
