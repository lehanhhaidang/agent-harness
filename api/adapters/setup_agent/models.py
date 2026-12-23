"""`ModelOptions` over the provider slice: which providers are installed, which have a key, and their suggestions."""

from collections.abc import Sequence

from enums.providers import ManagedModelKind
from libs.caller import WorkspaceId
from services.providers.contracts import MANAGED_PROVIDER
from services.providers.service import ProviderService


class ProviderModelOptions:
    def __init__(self, providers: ProviderService) -> None:
        self._providers = providers

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        return self._providers.configured_providers(workspace_id)

    def installed(self) -> Sequence[str]:
        """Lent models come first, as in the provider list a new agent takes its default from."""
        names = [plugin.manifest.name for plugin in self._providers.catalog.all()]
        return sorted(names, key=lambda name: name != MANAGED_PROVIDER)

    def require_model(self, workspace_id: WorkspaceId, provider: str | None, model: str | None) -> None:
        self._providers.require_model(workspace_id, provider, model)

    def suggested_model(self, workspace_id: WorkspaceId, provider: str) -> str | None:
        if provider == MANAGED_PROVIDER:
            lent = self._providers.managed.names(workspace_id, ManagedModelKind.CHAT) if self._providers.managed else ()
            return lent[0] if lent else None
        for plugin in self._providers.catalog.all():
            if plugin.manifest.name == provider:
                return plugin.manifest.model_placeholder
        return None
