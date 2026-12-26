from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from enums.accounts import WorkspaceRole
from enums.knowledge import IdentityMode
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.external_knowledge.contracts import (
    Asker,
    ExternalApiId,
    ExternalApiNotFoundError,
    ExternalApiSettings,
    ExternalCallError,
    ExternalConnection,
    ExternalQuery,
    ExternalRecord,
    InvalidExternalApiError,
    StoredExternalApi,
)
from services.external_knowledge.service import ExternalKnowledgeService
from services.knowledge.contracts import ExternalSource
from services.providers.contracts import SecretNeededForNewAddressError
from services.retrieval.contracts import Requester

CALLER = AdminCaller(account_id=AccountId(uuid4()), workspace_id=WorkspaceId(uuid4()), role=WorkspaceRole.OWNER)
SETTINGS = ExternalApiSettings(name=" Docs ", endpoint="https://kb.example.com/api/", api_key=" sk-secret-123456 ")


class ReversingCipher:
    def encrypt(self, plaintext: str, context: str) -> str:
        return f"{context}|{plaintext[::-1]}"

    def decrypt(self, ciphertext: str, context: str) -> str:
        stored_context, _, value = ciphertext.partition("|")
        if stored_context != context:
            raise ValueError("context")
        return value[::-1]


@dataclass
class MemoryStore:
    rows: dict[ExternalApiId, StoredExternalApi] = field(default_factory=dict)

    def list_apis(self, workspace_id: WorkspaceId) -> list[tuple[ExternalApiId, StoredExternalApi, int, datetime]]:
        return [(i, row, 0, datetime.now(UTC)) for i, row in self.rows.items()]

    def get_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> tuple[StoredExternalApi, int, datetime]:
        if api_id not in self.rows:
            raise ExternalApiNotFoundError
        return self.rows[api_id], 0, datetime.now(UTC)

    def create_api(self, workspace_id: WorkspaceId, api: StoredExternalApi) -> ExternalApiId:
        api_id = ExternalApiId(uuid4())
        self.rows[api_id] = api
        return api_id

    def update_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId, api: StoredExternalApi) -> None:
        self.rows[api_id] = api

    def delete_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> None:
        del self.rows[api_id]


@dataclass
class FakeGateway:
    fail_check: bool = False
    checked: list[ExternalConnection] = field(default_factory=list)
    asked: list[tuple[ExternalConnection, ExternalQuery, Asker]] = field(default_factory=list)

    def check(self, connection: ExternalConnection) -> None:
        self.checked.append(connection)
        if self.fail_check:
            raise ExternalCallError("refused")

    def retrieve(self, connection: ExternalConnection, query: ExternalQuery, asker: Asker) -> list[ExternalRecord]:
        self.asked.append((connection, query, asker))
        return [ExternalRecord("x", 0.5, None)]


def service(gateway: FakeGateway | None = None, store: MemoryStore | None = None) -> ExternalKnowledgeService:
    return ExternalKnowledgeService(
        store=store or MemoryStore(), gateway=gateway or FakeGateway(), cipher=ReversingCipher()
    )


def test_create_normalizes_probes_encrypts_and_masks() -> None:
    gateway, store = FakeGateway(), MemoryStore()

    record = service(gateway, store).create(CALLER, SETTINGS)

    assert (record.name, record.endpoint, record.identity_mode) == (
        "Docs",
        "https://kb.example.com/api",
        IdentityMode.ID,
    )
    assert record.masked_api_key.startswith("sk-s")
    assert "secret" not in record.masked_api_key
    assert gateway.checked[0].api_key == "sk-secret-123456"
    stored = next(iter(store.rows.values()))
    assert "sk-secret" not in stored.encrypted_api_key


def test_a_failed_probe_stores_nothing() -> None:
    store = MemoryStore()

    with pytest.raises(ExternalCallError):
        service(FakeGateway(fail_check=True), store).create(CALLER, SETTINGS)

    assert store.rows == {}


@pytest.mark.parametrize(
    "settings",
    [
        replace(SETTINGS, name="  "),
        replace(SETTINGS, endpoint="ftp://kb.example.com"),
        replace(SETTINGS, endpoint="https://user:pw@kb.example.com"),
        replace(SETTINGS, endpoint="https://kb.example.com/api?x=1"),
        replace(SETTINGS, api_key=" "),
        replace(SETTINGS, timeout_seconds=0),
        replace(SETTINGS, timeout_seconds=61),
    ],
)
def test_invalid_settings_are_refused_before_any_call(settings: ExternalApiSettings) -> None:
    gateway = FakeGateway()

    with pytest.raises(InvalidExternalApiError):
        service(gateway).create(CALLER, settings)

    assert gateway.checked == []


def test_the_masked_key_keeps_the_stored_key_on_update() -> None:
    gateway, store = FakeGateway(), MemoryStore()
    svc = service(gateway, store)
    created = svc.create(CALLER, SETTINGS)

    svc.update(CALLER, created.id, replace(SETTINGS, name="Docs 2", api_key=created.masked_api_key))

    assert gateway.checked[-1].api_key == "sk-secret-123456"
    assert svc.connection(CALLER.workspace_id, created.id).api_key == "sk-secret-123456"
    assert svc.get(CALLER, created.id).name == "Docs 2"


def test_search_sends_the_verified_identity() -> None:
    gateway, store = FakeGateway(), MemoryStore()
    svc = service(gateway, store)
    api = svc.create(CALLER, replace(SETTINGS, identity_mode=IdentityMode.FULL))
    query = ExternalQuery(knowledge_id="docs", query="q", top_k=3, score_threshold=0.0)

    svc.search(
        CALLER.workspace_id,
        ExternalSource(api_id=api.id, knowledge_id="docs"),
        query,
        Requester(subject="user-1", attributes={"name": "An"}),
    )

    connection, sent_query, asker = gateway.asked[0]
    assert (connection.api_key, connection.identity_mode, sent_query) == ("sk-secret-123456", IdentityMode.FULL, query)
    assert asker == Asker(subject="user-1", attributes={"name": "An"})


def test_the_stored_key_is_not_sent_to_a_new_endpoint() -> None:
    gateway = FakeGateway()
    svc = service(gateway)
    created = svc.create(CALLER, SETTINGS)
    moved = replace(SETTINGS, endpoint="https://elsewhere.example.com/api")

    with pytest.raises(SecretNeededForNewAddressError):
        svc.update(CALLER, created.id, replace(moved, api_key=created.masked_api_key))
    assert len(gateway.checked) == 1
    assert svc.get(CALLER, created.id).endpoint == created.endpoint

    assert svc.update(CALLER, created.id, moved).endpoint == moved.endpoint
