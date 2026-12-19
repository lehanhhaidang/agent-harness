"""In-memory fakes of the providers ports."""

from dataclasses import dataclass, field

from enums.providers import FieldType, ProviderErrorKind
from libs.caller import WorkspaceId
from services.providers.contracts import (
    ConnectionCheck,
    CredentialValues,
    FormField,
    ModelPlugin,
    ModelPluginManifest,
    ProviderModelOverrides,
    UnknownProviderError,
)

FAKE_MANIFEST = ModelPluginManifest(
    name="fake",
    label="Fake",
    description="Test plugin",
    credential_schema=(
        FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True),
        FormField(name="region", label="Region", type=FieldType.SELECT, options=("eu", "us"), default="eu"),
    ),
)
VALID_KEY = "fake-key-1234567890"


@dataclass
class FakeModelPlugin:
    checked: list[tuple[dict[str, str], str]] = field(default_factory=list)

    @property
    def manifest(self) -> ModelPluginManifest:
        return FAKE_MANIFEST

    def check_connection(self, credentials: CredentialValues, model: str) -> ConnectionCheck:
        self.checked.append((dict(credentials), model))
        if credentials.get("api_key") != VALID_KEY:
            return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.AUTH, message="bad key")
        return ConnectionCheck(ok=True)


class FakeCatalog:
    def __init__(self, *plugins: ModelPlugin) -> None:
        self._plugins = {p.manifest.name: p for p in plugins}

    def all(self) -> list[ModelPlugin]:
        return list(self._plugins.values())

    def get(self, name: str) -> ModelPlugin:
        if name not in self._plugins:
            raise UnknownProviderError
        return self._plugins[name]


class InMemoryCredentialStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[WorkspaceId, str], str] = {}
        self.overrides: dict[tuple[WorkspaceId, str], ProviderModelOverrides] = {}

    def get(self, workspace_id: WorkspaceId, provider: str) -> str | None:
        return self.rows.get((workspace_id, provider))

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        return {provider for (ws, provider) in self.rows if ws == workspace_id}

    def save(self, workspace_id: WorkspaceId, provider: str, encrypted: str) -> None:
        self.rows[(workspace_id, provider)] = encrypted

    def delete(self, workspace_id: WorkspaceId, provider: str) -> None:
        self.rows.pop((workspace_id, provider), None)
        self.overrides.pop((workspace_id, provider), None)

    def get_model_overrides(self, workspace_id: WorkspaceId, provider: str) -> ProviderModelOverrides:
        return self.overrides.get((workspace_id, provider), ProviderModelOverrides())

    def save_model_overrides(self, workspace_id: WorkspaceId, provider: str, overrides: ProviderModelOverrides) -> None:
        if (workspace_id, provider) in self.rows:
            self.overrides[(workspace_id, provider)] = overrides
