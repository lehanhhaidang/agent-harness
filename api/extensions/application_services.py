"""Composition root.

The only place that reads settings, chooses adapter implementations, and
constructs application services. Transport handlers and Celery tasks receive the
built container; nothing else constructs services or adapters.
"""

import secrets
from dataclasses import dataclass

from redis import Redis
from sqlalchemy import Engine

from adapters.auth.host_tokens import JwksHostTokenVerifier
from adapters.auth.passwords import Argon2PasswordHasher
from adapters.auth.redis_stores import RedisLoginLimiter, RedisRefreshTokenStore
from adapters.auth.tokens import CsrfTokens, JwtAccessTokenCodec
from adapters.auth.widget_tokens import JwtWidgetTokenCodec
from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from configs import HarnessSettings
from extensions.database import build_engine, build_session_factory
from extensions.redis_setup import build_redis
from libs.clock import utcnow
from libs.keys import derive_key
from providers.registry import build_plugin_catalog
from repositories.accounts.account_repository import SqlAccountStore
from repositories.accounts.setup_repository import SqlSetupStore
from repositories.apps.app_repository import SqlAppStore
from repositories.apps.prompt_repository import SqlPromptStore
from repositories.providers.credential_repository import SqlCredentialStore
from repositories.widget.widget_repository import SqlEndUserStore, SqlPublicAppDirectory
from services.accounts.members import MemberService
from services.accounts.sessions import SessionService
from services.accounts.setup import SetupService
from services.apps.service import AppService, PromptService
from services.providers.service import ProviderService
from services.system.health import HealthService
from services.widget.admission import WidgetAdmissionService


@dataclass(frozen=True, slots=True)
class ConsoleTransportSettings:
    """Values the Admin API transport needs; handlers never read settings directly."""

    cookie_secure: bool
    access_ttl: int
    refresh_ttl: int


@dataclass(frozen=True, slots=True)
class Resources:
    """Process-wide connections, closed on shutdown."""

    engine: Engine
    redis: Redis

    def close(self) -> None:
        self.engine.dispose()
        self.redis.close()


@dataclass(frozen=True, slots=True)
class ApplicationServices:
    """Every use case the transport layer and tasks may call, built once per process."""

    resources: Resources
    health: HealthService
    setup: SetupService
    sessions: SessionService
    members: MemberService
    providers: ProviderService
    apps: AppService
    prompts: PromptService
    widget: WidgetAdmissionService
    csrf: CsrfTokens
    console: ConsoleTransportSettings


def build_application_services(settings: HarnessSettings) -> ApplicationServices:
    master_key = settings.HARNESS_SECRET_KEY.get_secret_value()
    engine = build_engine(settings.SQLALCHEMY_DATABASE_URI)
    session_factory = build_session_factory(engine)
    redis = build_redis(settings.REDIS_URL)

    hasher = Argon2PasswordHasher()
    catalog = build_plugin_catalog()
    app_store = SqlAppStore(session_factory)
    accounts = SqlAccountStore(session_factory)
    init_password = settings.INIT_PASSWORD.get_secret_value() if settings.INIT_PASSWORD else None

    return ApplicationServices(
        resources=Resources(engine=engine, redis=redis),
        health=HealthService(name=settings.APP_NAME, version=settings.APP_VERSION),
        setup=SetupService(
            store=SqlSetupStore(session_factory), hasher=hasher, clock=utcnow, init_password=init_password
        ),
        sessions=SessionService(
            accounts=accounts,
            hasher=hasher,
            access_tokens=JwtAccessTokenCodec(
                derive_key(master_key, "admin-session"), settings.ACCESS_TOKEN_TTL_SECONDS, utcnow
            ),
            refresh_tokens=RedisRefreshTokenStore(redis, settings.REFRESH_TOKEN_TTL_SECONDS),
            limiter=RedisLoginLimiter(redis, settings.LOGIN_MAX_FAILURES, settings.LOGIN_LOCKOUT_SECONDS),
            clock=utcnow,
            access_ttl=settings.ACCESS_TOKEN_TTL_SECONDS,
            refresh_ttl=settings.REFRESH_TOKEN_TTL_SECONDS,
            timing_dummy_hash=hasher.hash(secrets.token_urlsafe(16)),
        ),
        members=MemberService(accounts=accounts, hasher=hasher),
        providers=ProviderService(
            catalog=catalog,
            store=SqlCredentialStore(session_factory),
            cipher=AesGcmCredentialCipher(derive_key(master_key, "provider-credentials")),
        ),
        apps=AppService(apps=app_store, catalog=catalog),
        prompts=PromptService(apps=app_store, prompts=SqlPromptStore(session_factory)),
        widget=WidgetAdmissionService(
            directory=SqlPublicAppDirectory(session_factory),
            end_users=SqlEndUserStore(session_factory),
            host_tokens=JwksHostTokenVerifier(),
            widget_tokens=JwtWidgetTokenCodec(
                derive_key(master_key, "widget-session"), settings.WIDGET_TOKEN_TTL_SECONDS, utcnow
            ),
            token_ttl=settings.WIDGET_TOKEN_TTL_SECONDS,
        ),
        csrf=CsrfTokens(derive_key(master_key, "admin-csrf")),
        console=ConsoleTransportSettings(
            cookie_secure=settings.COOKIE_SECURE,
            access_ttl=settings.ACCESS_TOKEN_TTL_SECONDS,
            refresh_ttl=settings.REFRESH_TOKEN_TTL_SECONDS,
        ),
    )
