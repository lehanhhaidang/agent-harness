"""Manage API keys and admit `/v1` callers.

Invariants:
- A key's secret is returned once at creation and never stored; lookups compare SHA-256 digests.
- Every failure to authenticate a key raises the same `InvalidApiKeyError`, so callers cannot tell a revoked
  key from an unknown one or from a key of a disabled deployment.
- Identity follows the key's mode only: a server key acts as itself (optionally naming its own user), and a
  verified user comes only from their host-signed token, checked exactly as widget host tokens are.
- End users belong to the deployment, not the key, so rotating a key keeps each user's history.
"""

import hashlib
import secrets
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from enums.deployments import ApiKeyIdentityMode
from libs.caller import AdminCaller, DeploymentId, EndUserCaller
from services.api_keys.contracts import (
    ApiKeyId,
    ApiKeyPrincipal,
    ApiKeyRecord,
    ApiKeyStore,
    CreatedApiKey,
    IdentityModeMismatchError,
    InvalidApiKeyError,
    InvalidApiKeySettingsError,
    InvalidExternalUserIdError,
    InvalidUserTokenError,
    NewApiKey,
)
from services.widget.contracts import (
    EndUserStore,
    HostAuthNotConfiguredError,
    HostTokenVerifier,
    InvalidHostTokenError,
    PublicAppDirectory,
)

SECRET_PREFIX = "dawkeep_sk_"
SECRET_BYTES = 32
DISPLAY_PREFIX_LENGTH = 12
MAX_NAME_LENGTH = 128
MAX_EXTERNAL_USER_ID_LENGTH = 128
TOUCH_INTERVAL = timedelta(minutes=1)
EXTERNAL_SUBJECT_PREFIX = "external:"
KEY_SUBJECT_PREFIX = "api-key:"


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def new_secret() -> str:
    return SECRET_PREFIX + secrets.token_urlsafe(SECRET_BYTES)


@dataclass(frozen=True, slots=True)
class ApiKeyService:
    store: ApiKeyStore
    max_keys: Callable[[], int]
    make_secret: Callable[[], str] = new_secret

    def create(
        self,
        caller: AdminCaller,
        deployment_id: DeploymentId,
        *,
        name: str,
        identity_mode: ApiKeyIdentityMode,
    ) -> CreatedApiKey:
        """Raises `InvalidApiKeySettingsError`, `ApiKeyLimitReachedError`, `DeploymentNotFoundError`, or
        `InvalidDeploymentKindError`."""
        cleaned = name.strip()
        if not 0 < len(cleaned) <= MAX_NAME_LENGTH:
            raise InvalidApiKeySettingsError
        secret = self.make_secret()
        record = self.store.create(
            caller.workspace_id,
            deployment_id,
            NewApiKey(
                name=cleaned,
                identity_mode=identity_mode,
                key_prefix=secret[:DISPLAY_PREFIX_LENGTH],
                key_hash=digest(secret),
            ),
            max_keys=self.max_keys(),
        )
        return CreatedApiKey(record=record, secret=secret)

    def list_keys(self, caller: AdminCaller, deployment_id: DeploymentId) -> list[ApiKeyRecord]:
        return self.store.list_keys(caller.workspace_id, deployment_id)

    def revoke(self, caller: AdminCaller, deployment_id: DeploymentId, key_id: ApiKeyId) -> None:
        self.store.delete(caller.workspace_id, deployment_id, key_id)


@dataclass(frozen=True, slots=True)
class ApiCaller:
    """A `/v1` caller: who they are, and the key they came with (for the per-key rate limit)."""

    caller: EndUserCaller
    api_key_id: ApiKeyId


@dataclass(frozen=True, slots=True)
class ApiAdmissionService:
    store: ApiKeyStore
    directory: PublicAppDirectory
    end_users: EndUserStore
    host_tokens: HostTokenVerifier
    clock: Callable[[], datetime]

    def admit(self, secret: str | None, *, external_user_id: str | None, user_token: str | None) -> ApiCaller:
        """Raises `InvalidApiKeyError`, `IdentityModeMismatchError`, `InvalidExternalUserIdError`, or
        `InvalidUserTokenError`."""
        principal = self.store.find_by_hash(digest(secret)) if secret else None
        if principal is None:
            raise InvalidApiKeyError
        now = self.clock()
        if principal.last_used_at is None or principal.last_used_at < now - TOUCH_INTERVAL:
            self.store.touch(principal.key_id, now, now - TOUCH_INTERVAL)
        if principal.identity_mode is ApiKeyIdentityMode.SERVER_KEY:
            if user_token is not None:
                raise IdentityModeMismatchError
            caller = self._server_caller(principal, external_user_id)
        else:
            if external_user_id is not None:
                raise IdentityModeMismatchError
            caller = self._verified_user_caller(principal, user_token)
        return ApiCaller(caller=caller, api_key_id=principal.key_id)

    def _server_caller(self, principal: ApiKeyPrincipal, external_user_id: str | None) -> EndUserCaller:
        if external_user_id is not None:
            _check_external_user_id(external_user_id)
            subject = EXTERNAL_SUBJECT_PREFIX + external_user_id
            attributes = {"id": external_user_id}
        else:
            subject = KEY_SUBJECT_PREFIX + str(principal.key_id)
            attributes = {}
        end_user_id = self.end_users.upsert(principal, subject, is_anonymous=False)
        return EndUserCaller(
            workspace_id=principal.workspace_id,
            app_id=principal.app_id,
            deployment_id=principal.deployment_id,
            end_user_id=end_user_id,
            attributes=attributes,
        )

    def _verified_user_caller(self, principal: ApiKeyPrincipal, user_token: str | None) -> EndUserCaller:
        app = self.directory.find_api_deployment(principal.workspace_id, principal.deployment_id)
        if app is None:
            raise InvalidApiKeyError
        if not user_token or not app.has_host_auth:
            raise InvalidUserTokenError
        try:
            claims = self.host_tokens.verify(user_token, app)
        except (InvalidHostTokenError, HostAuthNotConfiguredError) as error:
            raise InvalidUserTokenError from error
        end_user_id = self.end_users.upsert(principal, claims.subject, is_anonymous=False)
        return EndUserCaller(
            workspace_id=principal.workspace_id,
            app_id=principal.app_id,
            deployment_id=principal.deployment_id,
            end_user_id=end_user_id,
            attributes={"id": claims.subject, **claims.attributes},
        )


def _check_external_user_id(value: str) -> None:
    if not 0 < len(value) <= MAX_EXTERNAL_USER_ID_LENGTH or any(unicodedata.category(char) == "Cc" for char in value):
        raise InvalidExternalUserIdError
