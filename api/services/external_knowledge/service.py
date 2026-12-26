"""Connections to external knowledge services. Every admin (owner or admin) may manage them.

Invariants:
- API keys are stored encrypted, bound to their workspace, and never returned unmasked.
- A connection is saved only after its endpoint answered a probe (sources: an established
  platform's External Knowledge API checks the endpoint and key the same way).
"""

from dataclasses import dataclass, replace
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from libs.caller import AdminCaller, WorkspaceId
from services.external_knowledge.contracts import (
    MAX_TIMEOUT_SECONDS,
    Asker,
    ExternalApiId,
    ExternalApiRecord,
    ExternalApiSettings,
    ExternalApiStore,
    ExternalConnection,
    ExternalGateway,
    ExternalQuery,
    ExternalRecord,
    InvalidExternalApiError,
    SecretCipher,
    StoredExternalApi,
)
from services.knowledge.contracts import ExternalSource
from services.providers.contracts import SecretNeededForNewAddressError
from services.providers.credentials import mask_secret, same_address
from services.retrieval.contracts import Requester

MAX_NAME_LENGTH = 255
MAX_ENDPOINT_LENGTH = 2048
MAX_KEY_LENGTH = 4096


@dataclass(frozen=True, slots=True)
class ExternalKnowledgeService:
    store: ExternalApiStore
    gateway: ExternalGateway
    cipher: SecretCipher

    def list_apis(self, caller: AdminCaller) -> list[ExternalApiRecord]:
        return [
            self._record(caller.workspace_id, i, row, n, t)
            for i, row, n, t in self.store.list_apis(caller.workspace_id)
        ]

    def get(self, caller: AdminCaller, api_id: ExternalApiId) -> ExternalApiRecord:
        """Raises `ExternalApiNotFoundError`."""
        row, count, created = self.store.get_api(caller.workspace_id, api_id)
        return self._record(caller.workspace_id, api_id, row, count, created)

    def create(self, caller: AdminCaller, settings: ExternalApiSettings) -> ExternalApiRecord:
        """Validate, probe, encrypt, store. Raises `InvalidExternalApiError`, `ExternalCallError`, or
        `ExternalApiNameTakenError`."""
        checked = _checked(settings)
        self._probe(checked)
        api_id = self.store.create_api(caller.workspace_id, self._stored(caller, checked))
        return self.get(caller, api_id)

    def update(self, caller: AdminCaller, api_id: ExternalApiId, settings: ExternalApiSettings) -> ExternalApiRecord:
        """A key sent exactly as its masked form keeps the stored key, while the endpoint stays the same. Raises like
        `create`, `SecretNeededForNewAddressError`, or `ExternalApiNotFoundError`."""
        row, _, _ = self.store.get_api(caller.workspace_id, api_id)
        stored_key = self._decrypt(caller.workspace_id, row.encrypted_api_key)
        if settings.api_key.strip() == mask_secret(stored_key):
            if not same_address(settings.endpoint, row.endpoint):
                raise SecretNeededForNewAddressError
            settings = replace(settings, api_key=stored_key)
        checked = _checked(settings)
        self._probe(checked)
        self.store.update_api(caller.workspace_id, api_id, self._stored(caller, checked))
        return self.get(caller, api_id)

    def delete(self, caller: AdminCaller, api_id: ExternalApiId) -> None:
        """Raises `ExternalApiNotFoundError` or `ExternalApiInUseError`."""
        self.store.delete_api(caller.workspace_id, api_id)

    def connection(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> ExternalConnection:
        """The connection with its decrypted key, for retrieval. Raises `ExternalApiNotFoundError`."""
        row, _, _ = self.store.get_api(workspace_id, api_id)
        return ExternalConnection(
            id=api_id,
            endpoint=row.endpoint,
            api_key=self._decrypt(workspace_id, row.encrypted_api_key),
            identity_mode=row.identity_mode,
            timeout_seconds=row.timeout_seconds,
        )

    def search(
        self, workspace_id: WorkspaceId, source: ExternalSource, query: ExternalQuery, requester: Requester
    ) -> list[ExternalRecord]:
        """Ask the external service as `requester`. Raises `ExternalCallError` or `ExternalApiNotFoundError`.

        Only verified state is sent; how much follows the connection's identity mode.
        """
        connection = self.connection(workspace_id, source.api_id)
        asker = Asker(subject=requester.subject, attributes=dict(requester.attributes))
        return self.gateway.retrieve(connection, query, asker)

    def _probe(self, settings: ExternalApiSettings) -> None:
        self.gateway.check(
            ExternalConnection(
                id=ExternalApiId(UUID(int=0)),  # not stored yet
                endpoint=settings.endpoint,
                api_key=settings.api_key,
                identity_mode=settings.identity_mode,
                timeout_seconds=settings.timeout_seconds,
            )
        )

    def _stored(self, caller: AdminCaller, settings: ExternalApiSettings) -> StoredExternalApi:
        return StoredExternalApi(
            name=settings.name,
            endpoint=settings.endpoint,
            encrypted_api_key=self.cipher.encrypt(settings.api_key, _context(caller.workspace_id)),
            identity_mode=settings.identity_mode,
            timeout_seconds=settings.timeout_seconds,
            created_by=caller.account_id,
        )

    def _decrypt(self, workspace_id: WorkspaceId, ciphertext: str) -> str:
        return self.cipher.decrypt(ciphertext, _context(workspace_id))

    def _record(
        self, workspace_id: WorkspaceId, api_id: ExternalApiId, row: StoredExternalApi, count: int, created: datetime
    ) -> ExternalApiRecord:
        return ExternalApiRecord(
            id=api_id,
            name=row.name,
            endpoint=row.endpoint,
            masked_api_key=mask_secret(self._decrypt(workspace_id, row.encrypted_api_key)),
            identity_mode=row.identity_mode,
            timeout_seconds=row.timeout_seconds,
            knowledge_base_count=count,
            created_at=created,
        )


def _context(workspace_id: WorkspaceId) -> str:
    return f"external-knowledge:{workspace_id}"


def _checked(settings: ExternalApiSettings) -> ExternalApiSettings:
    name, endpoint, key = settings.name.strip(), settings.endpoint.strip().rstrip("/"), settings.api_key.strip()
    if not 0 < len(name) <= MAX_NAME_LENGTH:
        raise InvalidExternalApiError(f"The name must be 1 to {MAX_NAME_LENGTH} characters.")
    parts = urlsplit(endpoint)
    if parts.scheme not in {"http", "https"} or not parts.hostname or len(endpoint) > MAX_ENDPOINT_LENGTH:
        raise InvalidExternalApiError("The endpoint must be an http:// or https:// URL.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise InvalidExternalApiError("The endpoint must not contain credentials, a query, or a fragment.")
    if not 0 < len(key) <= MAX_KEY_LENGTH:
        raise InvalidExternalApiError("The API key is required.")
    if not 1 <= settings.timeout_seconds <= MAX_TIMEOUT_SECONDS:
        raise InvalidExternalApiError(f"The timeout must be 1 to {MAX_TIMEOUT_SECONDS} seconds.")
    return replace(settings, name=name, endpoint=endpoint, api_key=key)
