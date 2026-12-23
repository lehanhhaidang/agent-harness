"""How many tokens a model accepts at once, for any provider (spec P4-15)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from libs.caller import AdminCaller, WorkspaceId
from services.providers.contracts import (
    CUSTOM_PROVIDER_PREFIX,
    MANAGED_PROVIDER,
    ModelPluginCatalog,
    UnknownProviderError,
)

ASSUMED_CONTEXT_WINDOW = 32_768
"""For a model nobody knows: a low guess only means forgetting earlier, a high one a refused request."""


@runtime_checkable
class KnowsContextWindow(Protocol):
    """A model plugin that can tell the window of its models."""

    def context_window(self, model: str) -> int | None:
        """None when unknown. Never raises, and answers within a few seconds."""
        ...


class ContextWindowStore(Protocol):
    def get(self, workspace_id: WorkspaceId, provider: str, model: str) -> int | None: ...

    def save(self, workspace_id: WorkspaceId, provider: str, model: str, tokens: int | None) -> None:
        """Insert, replace, or with None remove."""
        ...


@dataclass(frozen=True, slots=True)
class ContextWindowView:
    entered: int | None
    """What an admin entered for this workspace."""
    detected: int | None
    """What the provider or the model registry says."""
    used: int


@dataclass(frozen=True, slots=True)
class ContextWindowService:
    catalog: ModelPluginCatalog
    store: ContextWindowStore
    managed: Callable[[WorkspaceId, str], tuple[str, str] | None] | None = None
    """The real provider and model behind an alias of the managed provider."""

    def window(self, workspace_id: WorkspaceId, provider: str, model: str) -> int:
        return (
            self.store.get(workspace_id, provider, model)
            or self._detected(workspace_id, provider, model)
            or ASSUMED_CONTEXT_WINDOW
        )

    def view(self, caller: AdminCaller, provider: str, model: str) -> ContextWindowView:
        """Raises `UnknownProviderError`."""
        if not provider.startswith(CUSTOM_PROVIDER_PREFIX):
            self.catalog.get(provider)
        entered = self.store.get(caller.workspace_id, provider, model)
        detected = self._detected(caller.workspace_id, provider, model)
        return ContextWindowView(entered=entered, detected=detected, used=entered or detected or ASSUMED_CONTEXT_WINDOW)

    def save(self, caller: AdminCaller, provider: str, model: str, tokens: int | None) -> ContextWindowView:
        """`None` goes back to the detected window. Raises `UnknownProviderError`."""
        if not provider.startswith(CUSTOM_PROVIDER_PREFIX):
            self.catalog.get(provider)
        self.store.save(caller.workspace_id, provider, model, tokens)
        return self.view(caller, provider, model)

    def _detected(self, workspace_id: WorkspaceId, provider: str, model: str) -> int | None:
        """Custom endpoints are never guessed: a model there may run with a smaller window than its name suggests."""
        if provider == MANAGED_PROVIDER:
            behind = self.managed(workspace_id, model) if self.managed else None
            if behind is None:
                return None
            provider, model = behind
        try:
            plugin = self.catalog.get(provider)
        except UnknownProviderError:
            return None
        return plugin.context_window(model) if isinstance(plugin, KnowsContextWindow) else None
