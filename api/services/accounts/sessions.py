"""Admin sign-in, token refresh, sign-out, and admission of signed-in admins."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from enums.accounts import AccountStatus
from libs.caller import AdminCaller
from services.accounts.contracts import (
    AccessClaims,
    AccessTokenCodec,
    AccountStore,
    InvalidCredentialsError,
    InvalidSessionError,
    LoginCandidate,
    LoginLimiter,
    LoginLockedError,
    PasswordHasher,
    RefreshTokenStore,
    SessionTokens,
    WorkspaceLockedError,
    WrongPasswordError,
    normalize_email,
)


@dataclass(frozen=True, slots=True)
class SessionService:
    """Issues and checks admin sessions.

    Invariants:
    - A refresh token is single-use: refreshing consumes it and issues a new one.
    - A disabled or removed account cannot sign in, refresh, or be admitted, even with a valid token.
    - Changing the password ends every other session of the account at once.
    - Failed sign-ins per email are limited; a locked email gets `LoginLockedError` without checking the password.
    """

    accounts: AccountStore
    hasher: PasswordHasher
    access_tokens: AccessTokenCodec
    refresh_tokens: RefreshTokenStore
    limiter: LoginLimiter
    clock: Callable[[], datetime]
    access_ttl: int
    refresh_ttl: int
    timing_dummy_hash: str
    """A valid hash of a random password, checked when the email is unknown so response time does not reveal it."""

    def sign_in(self, email: str, password: str) -> SessionTokens:
        """Raises `LoginLockedError` or `InvalidCredentialsError`. Records the login time on success."""
        normalized = normalize_email(email)
        if self.limiter.is_locked(normalized):
            raise LoginLockedError
        candidate = self.accounts.find_login_candidate(normalized)
        if candidate is None:
            self.hasher.verify(self.timing_dummy_hash, password)
        if candidate is None or not self._password_ok(candidate, password):
            self.limiter.record_failure(normalized)
            raise InvalidCredentialsError
        self.limiter.reset(normalized)
        if candidate.workspace_locked:
            raise WorkspaceLockedError
        self.accounts.record_login(candidate.account.id, self.clock())
        return self._issue(
            AccessClaims(candidate.account.id, candidate.workspace_id, session_version=candidate.session_version)
        )

    def refresh(self, refresh_token: str) -> SessionTokens:
        """Rotate the refresh token. Raises `InvalidSessionError` if it is unknown, used, or its account is gone."""
        claims = self.refresh_tokens.consume(refresh_token)
        if claims is None or self._active_member(claims) is None:
            raise InvalidSessionError
        return self._issue(claims)

    def sign_out(self, refresh_token: str | None) -> None:
        if refresh_token:
            self.refresh_tokens.revoke(refresh_token)

    def admit(self, access_token: str) -> AdminCaller:
        """Turn an access token into the caller identity. Raises `InvalidSessionError`."""
        claims = self.access_tokens.decode(access_token)
        member = self._active_member(claims)
        if member is None:
            raise InvalidSessionError
        return AdminCaller(
            account_id=member.account.id,
            workspace_id=member.workspace_id,
            role=member.role,
            is_system_admin=member.is_system_admin,
        )

    def change_password(self, caller: AdminCaller, current: str, new: str) -> SessionTokens:
        """End every session of the account and return a new one for the caller.

        Raises `WrongPasswordError`, or `LoginLockedError` after too many wrong ones: a stolen session must not
        become a way to guess the password.
        """
        candidate = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if candidate is None:
            raise InvalidSessionError
        email = candidate.account.email
        if self.limiter.is_locked(email):
            raise LoginLockedError
        if not self._password_ok(candidate, current):
            self.limiter.record_failure(email)
            raise WrongPasswordError
        self.limiter.reset(email)
        version = self.accounts.change_password(caller.account_id, self.hasher.hash(new))
        return self._issue(AccessClaims(caller.account_id, caller.workspace_id, session_version=version))

    def _password_ok(self, candidate: LoginCandidate, password: str) -> bool:
        if candidate.account.status is not AccountStatus.ACTIVE:
            return False
        return self.hasher.verify(candidate.password_hash, password)

    def _active_member(self, claims: AccessClaims) -> LoginCandidate | None:
        member = self.accounts.find_membership(claims.account_id, claims.workspace_id)
        if member is None or member.workspace_locked or member.account.status is not AccountStatus.ACTIVE:
            return None
        return member if member.session_version == claims.session_version else None

    def _issue(self, claims: AccessClaims) -> SessionTokens:
        return SessionTokens(
            account_id=claims.account_id,
            access_token=self.access_tokens.issue(claims),
            refresh_token=self.refresh_tokens.create(claims),
            access_expires_in=self.access_ttl,
            refresh_expires_in=self.refresh_ttl,
        )
