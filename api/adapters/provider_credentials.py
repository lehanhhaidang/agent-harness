"""Credentials for the chat and embeddings slices, backed by the providers slice."""

from collections.abc import Mapping

from libs.caller import WorkspaceId
from services.chat.contracts import ChatNotConfiguredError
from services.providers.service import ProviderService


class ProviderEmbeddingCredentials:
    """`EmbeddingCredentials` for the embeddings slice: the model provider's saved credentials."""

    def __init__(self, providers: ProviderService) -> None:
        self._providers = providers

    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        return self._providers.decrypted_credentials(workspace_id, provider)

    def configured(self, workspace_id: WorkspaceId) -> set[str]:
        return self._providers.configured_providers(workspace_id)


class ProviderJudgeCredentials:
    """`JudgeCredentials` for the evaluation slice: the judge provider's saved credentials, or None."""

    def __init__(self, providers: ProviderService) -> None:
        self._providers = providers

    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        return self._providers.decrypted_credentials(workspace_id, provider)


class ProviderServiceCredentials:
    def __init__(self, providers: ProviderService) -> None:
        self._providers = providers

    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str]:
        values = self._providers.decrypted_credentials(workspace_id, provider)
        if values is None:
            raise ChatNotConfiguredError
        return values
