"""Saved HTTP credentials: encryption, masking, hosts, and what an edit may do."""

from collections.abc import Mapping
from dataclasses import replace
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.accounts import WorkspaceRole
from enums.http_credentials import HttpCredentialKind
from libs.caller import AccountId, AdminCaller, WorkspaceId
from libs.clock import utcnow
from services.http_credentials.contracts import (
    HttpCredentialChange,
    HttpCredentialId,
    HttpCredentialInUseError,
    HttpCredentialNotFoundError,
    HttpCredentialRecord,
    HttpCredentialSecretNeededError,
    InvalidHttpCredentialError,
    NewHttpCredential,
    WorkflowUse,
)
from services.http_credentials.service import HttpCredentialService
from services.providers.contracts import InvalidCredentialsInputError

TOKEN = "tok-0123456789abcdef"
BEARER, HEADER, BASIC = HttpCredentialKind.BEARER, HttpCredentialKind.HEADER, HttpCredentialKind.BASIC


class MemoryStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[WorkspaceId, HttpCredentialId], HttpCredentialRecord] = {}
        self.used: dict[HttpCredentialId, tuple[WorkflowUse, ...]] = {}

    def list(self, workspace_id: WorkspaceId) -> list[HttpCredentialRecord]:
        return [row for (ws, _), row in self.rows.items() if ws == workspace_id]

    def get(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> HttpCredentialRecord:
        try:
            return self.rows[workspace_id, credential_id]
        except KeyError as error:
            raise HttpCredentialNotFoundError from error

    def create(
        self, workspace_id: WorkspaceId, new: NewHttpCredential, *, max_per_workspace: int
    ) -> HttpCredentialRecord:
        del max_per_workspace
        now = utcnow()
        row = HttpCredentialRecord(new.id, new.name, new.kind, new.allowed_hosts, new.encrypted_values, now, now)
        self.rows[workspace_id, new.id] = row
        return row

    def update(
        self, workspace_id: WorkspaceId, credential_id: HttpCredentialId, change: HttpCredentialChange
    ) -> HttpCredentialRecord:
        row = replace(
            self.get(workspace_id, credential_id),
            name=change.name,
            allowed_hosts=change.allowed_hosts,
            encrypted_values=change.encrypted_values,
        )
        self.rows[workspace_id, credential_id] = row
        return row

    def delete(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> None:
        del self.rows[workspace_id, credential_id]

    def uses(self, workspace_id: WorkspaceId) -> Mapping[HttpCredentialId, tuple[WorkflowUse, ...]]:
        del workspace_id
        return self.used


ADMIN = AdminCaller(account_id=AccountId(uuid4()), workspace_id=WorkspaceId(uuid4()), role=WorkspaceRole.ADMIN)


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def service(store: MemoryStore) -> HttpCredentialService:
    return HttpCredentialService(store, AesGcmCredentialCipher(b"k" * 32), lambda: HttpCredentialId(uuid4()))


def test_a_secret_is_stored_encrypted_shown_masked_and_given_to_a_run(
    service: HttpCredentialService, store: MemoryStore
) -> None:
    view = service.create(ADMIN, " Shop ", BEARER, ["API.shop.vn ", "api.shop.vn"], {"token": TOKEN})

    assert (view.record.name, view.record.allowed_hosts) == ("Shop", ("api.shop.vn",))
    assert TOKEN not in str(view)
    assert TOKEN not in store.rows[ADMIN.workspace_id, view.record.id].encrypted_values
    auth = service.auth(ADMIN.workspace_id, view.record.id)
    assert auth.values == {"token": TOKEN}
    assert TOKEN not in repr(auth)
    with pytest.raises(HttpCredentialNotFoundError):
        service.auth(WorkspaceId(uuid4()), view.record.id)


@pytest.mark.parametrize(
    "hosts",
    [[], ["*"], ["*.vn"], ["https://api.shop.vn"], ["api.shop.vn/v1"], ["api.shop.vn:8443"], ["a..b"], ["*shop.vn"]],
)
def test_hosts_must_be_names_or_subdomain_patterns(service: HttpCredentialService, hosts: list[str]) -> None:
    with pytest.raises(InvalidHttpCredentialError):
        service.create(ADMIN, "Shop", BEARER, hosts, {"token": TOKEN})


@pytest.mark.parametrize(
    ("kind", "values", "error"),
    [
        (BEARER, {}, InvalidCredentialsInputError),
        (BEARER, {"token": "a\r\nX-Other: 1"}, InvalidHttpCredentialError),
        (HEADER, {"name": "X Key", "value": TOKEN}, InvalidHttpCredentialError),
        (HEADER, {"name": "Host", "value": TOKEN}, InvalidHttpCredentialError),
        (BASIC, {"username": "a:b", "password": TOKEN}, InvalidHttpCredentialError),
    ],
)
def test_values_a_request_cannot_carry_are_refused(
    service: HttpCredentialService, kind: HttpCredentialKind, values: dict[str, str], error: type[Exception]
) -> None:
    with pytest.raises(error):
        service.create(ADMIN, "Shop", kind, ["api.shop.vn"], values)


def test_a_new_host_needs_the_secret_again(service: HttpCredentialService) -> None:
    view = service.create(ADMIN, "Shop", BEARER, ["api.shop.vn", "*.shop.com"], {"token": TOKEN})
    key, masked = view.record.id, dict(view.values)

    for submitted in (None, masked):
        for hosts in (["api.shop.vn", "evil.example"], ["*.shop.vn"]):
            with pytest.raises(HttpCredentialSecretNeededError):
                service.update(ADMIN, key, hosts=hosts, submitted=submitted)

    narrower = service.update(ADMIN, key, name="Shop 2", hosts=["a.shop.com"], submitted=masked)
    assert (narrower.record.name, narrower.record.allowed_hosts) == ("Shop 2", ("a.shop.com",))
    assert service.auth(ADMIN.workspace_id, key).values == {"token": TOKEN}
    service.update(ADMIN, key, hosts=["new.example"], submitted={"token": "another-token"})
    assert service.auth(ADMIN.workspace_id, key).values == {"token": "another-token"}


def test_a_credential_in_use_is_not_deleted(service: HttpCredentialService, store: MemoryStore) -> None:
    key = service.create(ADMIN, "Shop", BEARER, ["api.shop.vn"], {"token": TOKEN}).record.id
    store.used[key] = (WorkflowUse(uuid4(), "Orders"),)
    with pytest.raises(HttpCredentialInUseError, match="Orders"):
        service.delete(ADMIN, key)
    store.used.clear()
    service.delete(ADMIN, key)
    assert service.all(ADMIN) == []
