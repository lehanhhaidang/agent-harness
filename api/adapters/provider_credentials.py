"""`ModelCredentials` for the chat slice, backed by the providers slice."""

from collections.abc import Mapping

from libs.caller import WorkspaceId
from services.chat.contracts import ChatNotConfiguredError
from services.providers.service import ProviderService


class ProviderServiceCredentials:
    def __init__(self, providers: ProviderService) -> None:
        self._providers = providers

    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str]:
        values = self._providers.decrypted_credentials(workspace_id, provider)
        if values is None:
            raise ChatNotConfiguredError
        return values
