"""Self sign-up: a new account that owns a new workspace (spec P6-02)."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

from libs.caller import WorkspaceId
from libs.rate_limits import UNLIMITED, RateLimiter, RateRule, rate_limit_key
from services.accounts.contracts import (
    AccountStore,
    NewAccount,
    PasswordHasher,
    SetupStore,
    SignUpDisabledError,
    TooManySignUpsError,
    normalize_email,
)
from services.system.contracts import SignUpSettings

HOUR_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class SignUpInput:
    workspace_name: str
    name: str
    email: str
    password: str


@dataclass(frozen=True, slots=True)
class RegistrationService:
    """Invariants: nobody signs up unless the system admin allows it, nor before first-run setup, whose owner is the
    operator; each sign-up gets its own workspace and never joins another."""

    accounts: AccountStore
    setup: SetupStore
    hasher: PasswordHasher
    limiter: RateLimiter
    settings: Callable[[], SignUpSettings]
    """Read on every use: the system admin changes them while the server runs."""
    after_sign_up: Callable[[WorkspaceId], None]
    """Runs once the workspace exists: installs the Setup Agent (spec P4-03)."""

    def is_open(self) -> bool:
        return self.settings().enabled and self.setup.is_setup_done()

    def sign_up(self, data: SignUpInput, client_ip: str) -> WorkspaceId:
        """Raises `SignUpDisabledError`, `TooManySignUpsError`, or `EmailTakenError`."""
        if not self.is_open():
            raise SignUpDisabledError
        self._check_rate(client_ip)
        owner = NewAccount(
            email=normalize_email(data.email),
            name=data.name.strip(),
            password_hash=self.hasher.hash(data.password),
        )
        workspace_id = self.accounts.create_workspace(data.workspace_name.strip(), owner)
        self.after_sign_up(workspace_id)
        return workspace_id

    def _check_rate(self, client_ip: str) -> None:
        """Counts refused emails too, so the form cannot be used to look up many addresses."""
        maximum = self.settings().max_per_ip_per_hour
        if maximum == UNLIMITED:
            return
        digest = hashlib.sha256(client_ip.encode()).hexdigest()
        decision = self.limiter.hit([RateRule(rate_limit_key("install", "sign_up", digest), maximum, HOUR_SECONDS)])
        if not decision.allowed:
            raise TooManySignUpsError(decision.retry_after_seconds)
