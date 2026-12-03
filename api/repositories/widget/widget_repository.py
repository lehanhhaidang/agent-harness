"""SQL implementations of `PublicAppDirectory` and `EndUserStore`.

`find_by_code` is the one read not scoped by workspace: the app code is public
and globally unique, and the result carries the app's workspace, which scopes
everything after admission.
"""

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import AppId, EndUserId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, EndUser
from services.widget.contracts import PublicApp


class SqlPublicAppDirectory:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def find_by_code(self, app_code: str) -> PublicApp | None:
        with self._sessions() as session:
            app = session.scalar(select(App).where(App.app_code == app_code))
            if app is None:
                return None
            roles = session.execute(
                select(AppRole.name, AppRole.id)
                .where(AppRole.workspace_id == app.workspace_id, AppRole.app_id == app.id)
                .order_by(AppRole.created_at)
            )
            return PublicApp(
                workspace_id=WorkspaceId(app.workspace_id),
                app_id=AppId(app.id),
                site_key=app.site_key,
                role_ids={name: RoleId(role_id) for name, role_id in roles},
                anonymous_enabled=app.anonymous_enabled,
                anonymous_role=app.anonymous_role,
                jwt_issuer=app.jwt_issuer,
                jwt_audience=app.jwt_audience,
                jwks_url=app.jwks_url,
                roles_claim=app.roles_claim,
                allowed_origins=tuple(app.allowed_origins),
            )


class SqlEndUserStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert(self, app: PublicApp, subject: str, is_anonymous: bool) -> EndUserId:
        existing = self._touch(app, subject)
        if existing is not None:
            return existing
        try:
            with self._sessions.begin() as session:
                row = EndUser(
                    workspace_id=app.workspace_id,
                    app_id=app.app_id,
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

    def _touch(self, app: PublicApp, subject: str) -> EndUserId | None:
        """Update `last_seen_at` of an existing end user and return its id, or None."""
        lookup = select(EndUser.id).where(
            EndUser.workspace_id == app.workspace_id, EndUser.app_id == app.app_id, EndUser.subject == subject
        )
        with self._sessions.begin() as session:
            found = session.scalar(lookup)
            if found is None:
                return None
            session.execute(update(EndUser).where(EndUser.id == found).values(last_seen_at=utcnow()))
        return EndUserId(found)
