"""`ModelOptions` over the provider slice: which providers are installed, which have a key, and their suggestions."""

from collections.abc import Sequence

from libs.caller import WorkspaceId
from services.providers.service import ProviderService


class ProviderModelOptions:
    def __init__(self, providers: ProviderService) -> None:
        self._providers = providers

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        return self._providers.configured_providers(workspace_id)

    def installed(self) -> Sequence[str]:
        return [plugin.manifest.name for plugin in self._providers.catalog.all()]

    def suggested_model(self, provider: str) -> str | None:
        for plugin in self._providers.catalog.all():
            if plugin.manifest.name == provider:
                return plugin.manifest.model_placeholder
        return None
