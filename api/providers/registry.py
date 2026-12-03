"""Plugin catalogs: built-in model and embedding plugins plus any installed through entry points.

A third-party package registers a plugin under the entry-point group `harness.plugins.model`
or `harness.plugins.embedding`; the entry point must resolve to a zero-argument callable
(usually the plugin class) that returns the plugin. Third-party plugins are not handed the
guarded outbound client, so they must only call fixed endpoints.
"""

from collections.abc import Callable, Iterable
from importlib.metadata import entry_points

import httpx
from pydantic_ai.models import Model

from libs.outbound_http import OutboundHttp
from providers.embedding.openai import OpenAIEmbeddingPlugin
from providers.embedding.openrouter import OpenRouterEmbeddingPlugin
from providers.model.anthropic import AnthropicModelPlugin
from providers.model.base import PydanticAIModelPlugin
from providers.model.openai import OpenAIModelPlugin
from providers.model.openrouter import OpenRouterModelPlugin
from services.embeddings.contracts import EmbeddingPlugin
from services.providers.contracts import ModelPlugin, UnknownProviderError

MODEL_ENTRY_POINT_GROUP = "harness.plugins.model"
EMBEDDING_ENTRY_POINT_GROUP = "harness.plugins.embedding"


class PluginCatalog:
    """Invariant: plugin names are unique; a duplicate fails at startup instead of shadowing silently."""

    def __init__(self, plugins: Iterable[ModelPlugin]) -> None:
        self._plugins: dict[str, ModelPlugin] = {}
        for plugin in plugins:
            name = plugin.manifest.name
            if name in self._plugins:
                raise ValueError(f"duplicate model plugin name: {name}")
            self._plugins[name] = plugin

    def all(self) -> list[ModelPlugin]:
        return list(self._plugins.values())

    def get(self, name: str) -> ModelPlugin:
        plugin = self._plugins.get(name)
        if plugin is None:
            raise UnknownProviderError
        return plugin

    def build_model(
        self, provider: str, model: str, credentials: dict[str, str], http_client: httpx.AsyncClient
    ) -> Model:
        """A Pydantic AI model from the named plugin, sending through `http_client`. Raises `UnknownProviderError`."""
        plugin = self.get(provider)
        if not isinstance(plugin, PydanticAIModelPlugin):
            raise UnknownProviderError
        return plugin.build_model(credentials, model, http_client)


def builtin_model_plugins(outbound: OutboundHttp) -> list[ModelPlugin]:
    return [OpenAIModelPlugin(outbound), OpenRouterModelPlugin(outbound), AnthropicModelPlugin(outbound)]


def installed_model_plugins() -> list[ModelPlugin]:
    factories: list[Callable[[], ModelPlugin]] = [ep.load() for ep in entry_points(group=MODEL_ENTRY_POINT_GROUP)]
    return [factory() for factory in factories]


def build_plugin_catalog(outbound: OutboundHttp) -> PluginCatalog:
    return PluginCatalog([*builtin_model_plugins(outbound), *installed_model_plugins()])


class EmbeddingPluginRegistry:
    """Invariant: plugin names are unique; a duplicate fails at startup instead of shadowing silently."""

    def __init__(self, plugins: Iterable[EmbeddingPlugin]) -> None:
        self._plugins: dict[str, EmbeddingPlugin] = {}
        for plugin in plugins:
            name = plugin.manifest.name
            if name in self._plugins:
                raise ValueError(f"duplicate embedding plugin name: {name}")
            self._plugins[name] = plugin

    def all(self) -> list[EmbeddingPlugin]:
        return list(self._plugins.values())

    def find(self, name: str) -> EmbeddingPlugin | None:
        return self._plugins.get(name)


def builtin_embedding_plugins(outbound: OutboundHttp) -> list[EmbeddingPlugin]:
    return [OpenAIEmbeddingPlugin(outbound), OpenRouterEmbeddingPlugin(outbound)]


def build_embedding_registry(outbound: OutboundHttp) -> EmbeddingPluginRegistry:
    factories: list[Callable[[], EmbeddingPlugin]] = [
        ep.load() for ep in entry_points(group=EMBEDDING_ENTRY_POINT_GROUP)
    ]
    return EmbeddingPluginRegistry([*builtin_embedding_plugins(outbound), *(f() for f in factories)])
