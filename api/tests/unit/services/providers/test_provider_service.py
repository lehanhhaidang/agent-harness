"""Provider credential rules: validation, masking, encryption at rest, workspace isolation."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.accounts import WorkspaceRole
from enums.providers import ProviderErrorKind
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.providers.contracts import (
    CUSTOM_PROVIDER_NO_KEY,
    CredentialsNotConfiguredError,
    CustomProviderId,
    CustomProviderInput,
    CustomProviderNotFoundError,
    CustomProviderRecord,
    CustomProviderSlugTakenError,
    InvalidCredentialsInputError,
    SecretNeededForNewAddressError,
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


@dataclass
class InMemoryCustomProviderStore:
    rows: dict[tuple[WorkspaceId, CustomProviderId], CustomProviderRecord] = field(default_factory=dict)

    def list(self, workspace_id: WorkspaceId) -> list[CustomProviderRecord]:
        return [r for (ws, _), r in self.rows.items() if ws == workspace_id]

    def get(self, workspace_id: WorkspaceId, provider_id: CustomProviderId) -> CustomProviderRecord:
        row = self.rows.get((workspace_id, provider_id))
        if row is None:
            raise CustomProviderNotFoundError
        return row

    def get_by_slug(self, workspace_id: WorkspaceId, slug: str) -> CustomProviderRecord | None:
        return next((r for (ws, _), r in self.rows.items() if ws == workspace_id and r.slug == slug), None)

    def create(
        self,
        workspace_id: WorkspaceId,
        *,
        provider_id: CustomProviderId,
        slug: str,
        label: str,
        base_url: str,
        encrypted_api_key: str | None,
        models: tuple[str, ...],
    ) -> CustomProviderRecord:
        if self.get_by_slug(workspace_id, slug) is not None:
            raise CustomProviderSlugTakenError
        now = datetime.now(UTC)
        row = CustomProviderRecord(
            provider_id, workspace_id, slug, label, base_url, encrypted_api_key, models, now, now
        )
        self.rows[(workspace_id, provider_id)] = row
        return row

    def update(
        self,
        workspace_id: WorkspaceId,
        provider_id: CustomProviderId,
        *,
        label: str,
        base_url: str,
        encrypted_api_key: str | None,
        models: tuple[str, ...],
    ) -> CustomProviderRecord:
        current = self.get(workspace_id, provider_id)
        updated = CustomProviderRecord(
            current.id,
            workspace_id,
            current.slug,
            label,
            base_url,
            encrypted_api_key,
            models,
            current.created_at,
            datetime.now(UTC),
        )
        self.rows[(workspace_id, provider_id)] = updated
        return updated

    def delete(self, workspace_id: WorkspaceId, provider_id: CustomProviderId) -> None:
        if (workspace_id, provider_id) not in self.rows:
            raise CustomProviderNotFoundError
        del self.rows[(workspace_id, provider_id)]


def test_custom_providers_crud_masking_and_resolution(plugin, store) -> None:
    custom = InMemoryCustomProviderStore()
    svc = ProviderService(
        catalog=FakeCatalog(plugin),
        store=store,
        cipher=AesGcmCredentialCipher(b"k" * 32),
        custom=custom,
        model_overrides=store,
    )
    caller = admin()
    other = admin()

    local = svc.create_custom(
        caller,
        CustomProviderInput(
            label="Local Ollama",
            base_url="http://localhost:11434/v1/",
            models=("qwen3:8b", " qwen3:8b ", "llama3.3"),
        ),
    )
    deepseek = svc.create_custom(
        caller,
        CustomProviderInput(
            label="DeepSeek",
            base_url="https://api.deepseek.com/v1",
            api_key=VALID_KEY,
            models=("deepseek-chat",),
        ),
    )

    assert local.provider == "custom:local-ollama"
    assert local.models == ("qwen3:8b", "llama3.3")
    assert svc.decrypted_credentials(caller.workspace_id, local.provider) == {
        "api_key": CUSTOM_PROVIDER_NO_KEY,
        "base_url": "http://localhost:11434/v1",
    }
    assert deepseek.masked_api_key == mask_secret(VALID_KEY)
    assert svc.configured_providers(caller.workspace_id) == {"custom:local-ollama", "custom:deepseek"}
    assert svc.configured_providers(other.workspace_id) == set()
    assert [s.manifest.name for s in svc.list(caller) if s.is_custom] == ["custom:local-ollama", "custom:deepseek"]

    # Echoing masked key preserves secret; empty string clears it.
    svc.update_custom(
        caller,
        deepseek.id,
        CustomProviderInput(label="DeepSeek", base_url="https://api.deepseek.com/v1", api_key=mask_secret(VALID_KEY)),
    )
    assert svc.decrypted_credentials(caller.workspace_id, deepseek.provider) == {
        "api_key": VALID_KEY,
        "base_url": "https://api.deepseek.com/v1",
    }
    svc.update_custom(
        caller,
        deepseek.id,
        CustomProviderInput(label="DeepSeek", base_url="https://api.deepseek.com/v1", api_key=""),
    )
    assert svc.decrypted_credentials(caller.workspace_id, deepseek.provider) == {
        "api_key": CUSTOM_PROVIDER_NO_KEY,
        "base_url": "https://api.deepseek.com/v1",
    }

    with pytest.raises(InvalidCredentialsInputError):
        svc.create_custom(caller, CustomProviderInput(label="Bad", base_url="ftp://example.com"))

    svc.delete_custom(caller, local.id)
    assert svc.decrypted_credentials(caller.workspace_id, local.provider) is None


def test_add_and_remove_provider_models_for_builtin_and_custom(plugin, store) -> None:
    custom = InMemoryCustomProviderStore()
    svc = ProviderService(
        catalog=FakeCatalog(plugin),
        store=store,
        cipher=AesGcmCredentialCipher(b"k" * 32),
        custom=custom,
        model_overrides=store,
    )
    caller = admin()

    svc.save_credentials(caller, "fake", {"api_key": VALID_KEY})
    assert svc.add_model(caller, "fake", "openai/gpt-6-custom") == ("openai/gpt-6-custom",)
    assert svc.add_model(caller, "fake", "openai/gpt-6-custom") == ("openai/gpt-6-custom",)
    assert svc.list(caller)[0].manifest.suggested_models == ("openai/gpt-6-custom",)
    assert svc.remove_model(caller, "fake", "openai/gpt-6-custom") == ()
    assert svc.list(caller)[0].manifest.suggested_models == ()

    created = svc.create_custom(
        caller,
        CustomProviderInput(label="VLLM", base_url="http://localhost:8000/v1", models=("m1",)),
    )
    assert svc.add_model(caller, created.provider, "m2") == ("m1", "m2")
    assert svc.remove_model(caller, created.provider, "m1") == ("m2",)


ELSEWHERE = "https://elsewhere.example/v1"


@pytest.mark.parametrize("key", [None, mask_secret(VALID_KEY)], ids=["left out", "masked"])
def test_a_custom_provider_moves_only_with_its_key(key, plugin, store) -> None:
    svc = ProviderService(
        catalog=FakeCatalog(plugin),
        store=store,
        cipher=AesGcmCredentialCipher(b"k" * 32),
        custom=InMemoryCustomProviderStore(),
    )
    caller = admin()
    made = svc.create_custom(caller, CustomProviderInput(label="A", base_url="https://a.example/v1", api_key=VALID_KEY))

    with pytest.raises(SecretNeededForNewAddressError):
        svc.update_custom(caller, made.id, CustomProviderInput(label="A", base_url=ELSEWHERE, api_key=key))
    with pytest.raises(SecretNeededForNewAddressError):
        svc.check_custom(caller, made.id, "m", base_url=ELSEWHERE, api_key=key)
    assert plugin.checked == []
    assert svc.list_custom(caller)[0].base_url == "https://a.example/v1"

    svc.update_custom(caller, made.id, CustomProviderInput(label="B", base_url="https://a.example/v1/", api_key=key))
    svc.update_custom(caller, made.id, CustomProviderInput(label="B", base_url=ELSEWHERE, api_key=VALID_KEY))
    assert svc.list_custom(caller)[0].base_url == ELSEWHERE


def test_a_custom_provider_without_a_key_moves_freely(plugin, store) -> None:
    svc = ProviderService(
        catalog=FakeCatalog(plugin),
        store=store,
        cipher=AesGcmCredentialCipher(b"k" * 32),
        custom=InMemoryCustomProviderStore(),
    )
    caller = admin()
    made = svc.create_custom(caller, CustomProviderInput(label="A", base_url="https://a.example/v1"))

    assert svc.update_custom(caller, made.id, CustomProviderInput(label="A", base_url=ELSEWHERE)).base_url == ELSEWHERE
