"""Running a model the system admin lends to a workspace."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from enums.providers import ManagedModelKind, ProviderErrorKind
from libs.caller import WorkspaceId
from services.managed_models.contracts import (
    ManagedCall,
    ManagedModelRefusedError,
    ManagedModelStore,
    MonthlyTokens,
    SystemCredentialId,
)
from services.providers.contracts import CredentialCipher

NOT_LENT = "This model is no longer available. Choose another one."
NO_TOKENS = "This workspace has used up its tokens for this month."


@dataclass(frozen=True, slots=True)
class ManagedModelService:
    """Implements `ManagedModelGate` and `ManagedModelNames`. Reads the database on every call, so a changed key,
    model, or limit works at once in the API and the workers."""

    store: ManagedModelStore
    cipher: CredentialCipher
    clock: Callable[[], datetime]

    def names(self, workspace_id: WorkspaceId, kind: ManagedModelKind) -> tuple[str, ...]:
        return tuple(model.alias for model in self.store.models(workspace_id) if model.kind is kind)

    def upstream(self, workspace_id: WorkspaceId, alias: str) -> tuple[str, str] | None:
        """The real provider and model, for facts such as the context window. Never show them to the workspace."""
        found = self.store.find(workspace_id, alias)
        return (found[0].provider, found[0].upstream_model) if found else None

    def open(self, workspace_id: WorkspaceId, kind: ManagedModelKind, alias: str) -> ManagedCall:
        found = self.store.find(workspace_id, alias)
        if found is None or found[0].kind is not kind:
            raise ManagedModelRefusedError(ProviderErrorKind.INVALID_REQUEST, NOT_LENT)
        model, encrypted = found
        values = json.loads(self.cipher.decrypt(encrypted, credential_context(model.credential_id)))
        return ManagedCall(workspace_id, alias, model.provider, model.upstream_model, values)

    def require_tokens(self, workspace_id: WorkspaceId) -> None:
        tokens = self.tokens(workspace_id)
        if tokens.limit is not None and tokens.used >= tokens.limit:
            raise ManagedModelRefusedError(ProviderErrorKind.QUOTA, NO_TOKENS)

    def record(self, call: ManagedCall, input_tokens: int, output_tokens: int) -> None:
        if input_tokens or output_tokens:
            self.store.add_tokens(call, month_of(self.clock()), input_tokens, output_tokens)

    def tokens(self, workspace_id: WorkspaceId) -> MonthlyTokens:
        return self.store.tokens(workspace_id, month_of(self.clock()))


def credential_context(credential_id: SystemCredentialId) -> str:
    return f"system-credential:{credential_id}"


def month_of(moment: datetime) -> date:
    return moment.date().replace(day=1)
