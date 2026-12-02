"""Provider credential rules: validation, masking, encryption at rest, workspace isolation."""

from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.accounts import WorkspaceRole
from enums.providers import ProviderErrorKind
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.providers.contracts import (
    CredentialsNotConfiguredError,
    InvalidCredentialsInputError,
    UnknownProviderError,
)
from services.providers.credentials import mask_secret
from services.providers.service import ProviderService
from tests.fakes.providers import VALID_KEY, FakeCatalog, FakeModelPlugin, InMemoryCredentialStore


def admin(workspace_id: WorkspaceId | None = None) -> AdminCaller:
    return AdminCaller(
        account_id=AccountId(uuid4()), workspace_id=workspace_id or WorkspaceId(uuid4()), role=WorkspaceRole.ADMIN
    )


@pytest.fixture
def plugin() -> FakeModelPlugin:
    return FakeModelPlugin()


@pytest.fixture
def store() -> InMemoryCredentialStore:
    return InMemoryCredentialStore()


@pytest.fixture
def service(plugin: FakeModelPlugin, store: InMemoryCredentialStore) -> ProviderService:
    return ProviderService(catalog=FakeCatalog(plugin), store=store, cipher=AesGcmCredentialCipher(b"k" * 32))


def test_saved_credentials_are_encrypted_and_returned_masked(service, store) -> None:
    caller = admin()

    masked = service.save_credentials(caller, "fake", {"api_key": VALID_KEY})

    assert masked.values == {"api_key": mask_secret(VALID_KEY), "region": "eu"}
    (stored,) = store.rows.values()
    assert VALID_KEY not in stored
    assert service.get_credentials(caller, "fake").values["api_key"] == mask_secret(VALID_KEY)


def test_echoed_masked_secret_keeps_the_stored_value(service, plugin) -> None:
    caller = admin()
    service.save_credentials(caller, "fake", {"api_key": VALID_KEY})

    service.save_credentials(caller, "fake", {"api_key": mask_secret(VALID_KEY), "region": "us"})

    assert service.check_connection(caller, "fake", "m").ok
    assert plugin.checked[-1] == ({"api_key": VALID_KEY, "region": "us"}, "m")


def test_invalid_values_are_rejected_with_field_names(service) -> None:
    with pytest.raises(InvalidCredentialsInputError, match="API key is required.*Region must be one of"):
        service.save_credentials(admin(), "fake", {"region": "mars"})


def test_credentials_are_isolated_per_workspace(service) -> None:
    service.save_credentials(admin(), "fake", {"api_key": VALID_KEY})

    other = admin()
    with pytest.raises(CredentialsNotConfiguredError):
        service.get_credentials(other, "fake")
    assert [s.configured for s in service.list(other)] == [False]


def test_ciphertext_copied_to_another_workspace_does_not_decrypt(service, store) -> None:
    owner = admin()
    service.save_credentials(owner, "fake", {"api_key": VALID_KEY})
    other = admin()
    store.rows[(other.workspace_id, "fake")] = store.rows[(owner.workspace_id, "fake")]

    with pytest.raises(ValueError, match="authentication"):
        service.get_credentials(other, "fake")


def test_check_connection_uses_unsaved_values_without_storing_them(service, store) -> None:
    result = service.check_connection(admin(), "fake", "m", {"api_key": "wrong-key-000000"})

    assert (result.ok, result.error_kind) == (False, ProviderErrorKind.AUTH)
    assert store.rows == {}


def test_unknown_provider_and_missing_credentials(service) -> None:
    with pytest.raises(UnknownProviderError):
        service.save_credentials(admin(), "nope", {})
    with pytest.raises(CredentialsNotConfiguredError):
        service.check_connection(admin(), "fake", "m")


def test_delete_removes_credentials(service) -> None:
    caller = admin()
    service.save_credentials(caller, "fake", {"api_key": VALID_KEY})

    service.delete_credentials(caller, "fake")

    with pytest.raises(CredentialsNotConfiguredError):
        service.get_credentials(caller, "fake")
