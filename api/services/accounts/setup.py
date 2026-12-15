"""First-run setup: create the default workspace and its owner exactly once."""

import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from libs.caller import WorkspaceId
from services.accounts.contracts import (
    InitPasswordRequiredError,
    NewAccount,
    PasswordHasher,
    SetupAlreadyDoneError,
    SetupStore,
    normalize_email,
)


@dataclass(frozen=True, slots=True)
class SetupStatus:
    done: bool
    init_password_required: bool


@dataclass(frozen=True, slots=True)
class SetupInput:
    workspace_name: str
    owner_email: str
    owner_name: str
    owner_password: str
    init_password: str | None
    """None when the caller did not send one."""


@dataclass(frozen=True, slots=True)
class SetupService:
    """Runs first-run setup.

    `init_password` is the configured setup password; None or empty disables the gate.
    Invariant: at most one setup ever succeeds (the store enforces it atomically).
    """

    store: SetupStore
    hasher: PasswordHasher
    clock: Callable[[], datetime]
    init_password: str | None
    after_setup: Callable[[WorkspaceId], None] | None = None
    """Runs once the workspace exists: installs the Setup Agent (spec P4-03)."""

    def status(self) -> SetupStatus:
        return SetupStatus(done=self.store.is_setup_done(), init_password_required=bool(self.init_password))

    def run(self, data: SetupInput) -> WorkspaceId:
        """Create the workspace and owner.

        Raises `SetupAlreadyDoneError` once setup has happened, and `InitPasswordRequiredError`
        when a setup password is configured and the given one does not match.
        """
        if self.store.is_setup_done():
            raise SetupAlreadyDoneError
        self._check_init_password(data.init_password)
        owner = NewAccount(
            email=normalize_email(data.owner_email),
            name=data.owner_name.strip(),
            password_hash=self.hasher.hash(data.owner_password),
        )
        workspace_id = self.store.complete_setup(data.workspace_name.strip(), owner, self.clock())
        if self.after_setup is not None:
            self.after_setup(workspace_id)
        return workspace_id

    def _check_init_password(self, given: str | None) -> None:
        if not self.init_password:
            return
        if given is None or not hmac.compare_digest(given.encode(), self.init_password.encode()):
            raise InitPasswordRequiredError
