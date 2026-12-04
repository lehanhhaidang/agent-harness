"""Records, ports, and errors of external knowledge connections.

Contract (sources: an established platform's External Knowledge API; ours adds `user`):
`POST {endpoint}/retrieval` with `Authorization: Bearer <key>` and a JSON body
`{knowledge_id, query, retrieval_setting: {top_k, score_threshold}, metadata_condition, user?}`,
answered by `{records: [{content, score, title, metadata}]}`.

`user` is sent according to the connection's `IdentityMode`. The identity comes from a host-signed
token that the harness verified, so the external service may filter by it; it authenticates the
harness itself through the bearer key.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import NewType, Protocol
from uuid import UUID

from enums.knowledge import IdentityMode
from libs.caller import AccountId, RoleId, WorkspaceId

ExternalApiId = NewType("ExternalApiId", UUID)

DEFAULT_TIMEOUT_SECONDS = 10
MAX_TIMEOUT_SECONDS = 60
MAX_KNOWLEDGE_ID_LENGTH = 512

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ExternalApiSettings:
    name: str
    endpoint: str
    """Base URL; the harness appends `/retrieval`."""
    api_key: str
    """Plain text on the way in; a masked echo of the stored key keeps it."""
    identity_mode: IdentityMode = IdentityMode.ID_AND_ROLES
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS


@dataclass(frozen=True, slots=True)
class ExternalApiRecord:
    """What the Admin UI sees: the key is masked."""

    id: ExternalApiId
    name: str
    endpoint: str
    masked_api_key: str
    identity_mode: IdentityMode
    timeout_seconds: int
    knowledge_base_count: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ExternalConnection:
    """A connection ready to call, with the decrypted key. Never leaves the server."""

    id: ExternalApiId
    endpoint: str
    api_key: str
    identity_mode: IdentityMode
    timeout_seconds: int


@dataclass(frozen=True, slots=True)
class Asker:
    """Who an external service is told is asking, from verified state only."""

    subject: str | None = None
    """The host's user id; None for anonymous visitors and for admins testing retrieval."""
    role_names: tuple[str, ...] = ()
    attributes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExternalQuery:
    knowledge_id: str
    query: str
    top_k: int
    score_threshold: float


@dataclass(frozen=True, slots=True)
class ExternalRecord:
    content: str
    score: float
    """Clamped to 0..1; a record without a score gets 0."""
    title: str | None


@dataclass(frozen=True, slots=True)
class StoredExternalApi:
    """Row data for the store: the key already encrypted."""

    name: str
    endpoint: str
    encrypted_api_key: str
    identity_mode: IdentityMode
    timeout_seconds: int
    created_by: AccountId | None


# ---------- errors ----------


class ExternalKnowledgeError(Exception):
    """Base error of the slice. `message` is safe to show to an admin."""

    message = "The external knowledge connection could not be used."

    def __init__(self, message: str | None = None) -> None:
        if message:
            self.message = message
        super().__init__(self.message)


class ExternalApiNotFoundError(ExternalKnowledgeError):
    message = "This external knowledge connection does not exist."


class ExternalApiNameTakenError(ExternalKnowledgeError):
    message = "Another external knowledge connection already has this name."


class InvalidExternalApiError(ExternalKnowledgeError):
    pass


class ExternalApiInUseError(ExternalKnowledgeError):
    message = "Knowledge bases still use this connection. Delete them first."


class ExternalCallError(ExternalKnowledgeError):
    """The external service could not be reached, refused, or answered outside the contract."""


# ---------- ports ----------


class ExternalApiStore(Protocol):
    """Every call is scoped to the workspace; another workspace's connections behave as missing."""

    def list_apis(self, workspace_id: WorkspaceId) -> list[tuple[ExternalApiId, StoredExternalApi, int, datetime]]:
        """(id, row, knowledge bases using it, created_at) per connection, by name."""
        ...

    def get_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> tuple[StoredExternalApi, int, datetime]:
        """Raises `ExternalApiNotFoundError`."""
        ...

    def create_api(self, workspace_id: WorkspaceId, api: StoredExternalApi) -> ExternalApiId:
        """Raises `ExternalApiNameTakenError`."""
        ...

    def update_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId, api: StoredExternalApi) -> None:
        """Raises `ExternalApiNotFoundError` or `ExternalApiNameTakenError`."""
        ...

    def delete_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> None:
        """Raises `ExternalApiNotFoundError` or `ExternalApiInUseError`."""
        ...

    def role_names(self, workspace_id: WorkspaceId, role_ids: Sequence[RoleId]) -> tuple[str, ...]:
        """Names of the roles that still exist, in the order given."""
        ...


class ExternalGateway(Protocol):
    def check(self, connection: ExternalConnection) -> None:
        """Probe the endpoint with an empty query. Raises `ExternalCallError` when it cannot be reached,
        does not exist, or refuses the key; any other answer passes."""
        ...

    def retrieve(self, connection: ExternalConnection, query: ExternalQuery, asker: Asker) -> list[ExternalRecord]:
        """Raises `ExternalCallError`. Sends `user` according to the connection's identity mode."""
        ...


class SecretCipher(Protocol):
    def encrypt(self, plaintext: str, context: str) -> str: ...

    def decrypt(self, ciphertext: str, context: str) -> str:
        """Raises `ValueError` when tampered with or the context differs."""
        ...
