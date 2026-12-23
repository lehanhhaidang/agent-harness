"""Plugin catalogs: built-in model, embedding, tool, and code sandbox plugins plus any installed through entry points.

A third-party package registers a plugin under the entry-point group `agent_harness.plugins.model`,
`agent_harness.plugins.embedding`, `agent_harness.plugins.tool`, or `agent_harness.plugins.code_sandbox`;
the entry point must resolve to a zero-argument callable (usually the plugin class) that returns the plugin.
Third-party plugins are not handed the guarded outbound client, so they must only call fixed endpoints.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib.metadata import entry_points

import httpx
from pydantic_ai.models import Model

from libs.outbound_http import GuardedOutboundHttp, OutboundHttp
from providers.channel.discord import DiscordChannelPlugin
from providers.channel.telegram import TelegramChannelPlugin
from providers.embedding.openai import OpenAIEmbeddingPlugin
from providers.embedding.openrouter import OpenRouterEmbeddingPlugin
from providers.managed import ManagedEmbeddingPlugin, ManagedModelPlugin, ManagedRerankPlugin
from providers.model.anthropic import AnthropicModelPlugin
from providers.model.base import PydanticAIModelPlugin
from providers.model.openai import OpenAIModelPlugin
from providers.model.openrouter import OpenRouterModelPlugin
from providers.rerank.cohere_compatible import openai_compatible_rerank_plugin, openrouter_rerank_plugin
from providers.sandbox.e2b import E2BSandbox
from providers.sandbox.monty import MontySandbox
from providers.tool.admin import AdminToolPlugin
from providers.tool.ask import AskToolPlugin
from providers.tool.code import CodeRunner, CodeToolPlugin
from providers.tool.email import EmailToolPlugin, guarded_connect
from providers.tool.knowledge import AppKnowledgeSearch, KnowledgeToolPlugin
from providers.tool.math import MathToolPlugin
from providers.tool.search import brave_plugin, searxng_plugin, tavily_plugin
from providers.tool.time import TimeToolPlugin
from providers.tool.web import WebToolPlugin
from providers.tool.wikipedia import WikipediaToolPlugin
from services.admin_tools.service import AdminToolService
from services.channels.contracts import ChannelPlugin, UnknownChannelError
from services.embeddings.contracts import EmbeddingPlugin
from services.managed_models.contracts import ManagedModelGate
from services.providers.contracts import CUSTOM_PROVIDER_PREFIX, ModelPlugin, UnknownProviderError
from services.retrieval.contracts import RerankPlugin
from services.sandbox.contracts import CodeSandbox, UnknownSandboxProviderError
from services.tools.contracts import ToolPlugin, UnknownToolError, UnknownToolPluginError

MODEL_ENTRY_POINT_GROUP = "agent_harness.plugins.model"
EMBEDDING_ENTRY_POINT_GROUP = "agent_harness.plugins.embedding"
RERANK_ENTRY_POINT_GROUP = "agent_harness.plugins.rerank"
TOOL_ENTRY_POINT_GROUP = "agent_harness.plugins.tool"
CODE_SANDBOX_ENTRY_POINT_GROUP = "agent_harness.plugins.code_sandbox"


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
        target = "openai" if provider.startswith(CUSTOM_PROVIDER_PREFIX) else provider
        plugin = self.get(target)
        if not isinstance(plugin, PydanticAIModelPlugin):
            raise UnknownProviderError
        return plugin.build_model(credentials, model, http_client)


class ChannelPluginCatalog:
    """Built-in channel plugins only (spec P4-08). Invariant: names are unique."""

    def __init__(self, plugins: Iterable[ChannelPlugin]) -> None:
        self._plugins: dict[str, ChannelPlugin] = {}
        for plugin in plugins:
            name = plugin.manifest.name
            if name in self._plugins:
                raise ValueError(f"duplicate channel plugin name: {name}")
            self._plugins[name] = plugin

    def all(self) -> list[ChannelPlugin]:
        return list(self._plugins.values())

    def get(self, name: str) -> ChannelPlugin:
        plugin = self._plugins.get(name)
        if plugin is None:
            raise UnknownChannelError
        return plugin


def build_channel_catalog(outbound: OutboundHttp) -> ChannelPluginCatalog:
    return ChannelPluginCatalog([TelegramChannelPlugin(outbound), DiscordChannelPlugin(outbound)])


def builtin_model_plugins(outbound: OutboundHttp) -> list[ModelPlugin]:
    return [OpenAIModelPlugin(outbound), OpenRouterModelPlugin(outbound), AnthropicModelPlugin(outbound)]


def installed_model_plugins() -> list[ModelPlugin]:
    factories: list[Callable[[], ModelPlugin]] = [ep.load() for ep in entry_points(group=MODEL_ENTRY_POINT_GROUP)]
    return [factory() for factory in factories]


def build_plugin_catalog(outbound: OutboundHttp, gate: ManagedModelGate) -> PluginCatalog:
    plugins = [*builtin_model_plugins(outbound), *installed_model_plugins()]
    real = {p.manifest.name: p for p in plugins if isinstance(p, PydanticAIModelPlugin)}
    return PluginCatalog([*plugins, ManagedModelPlugin(outbound, real, gate)])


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


def build_embedding_registry(outbound: OutboundHttp, gate: ManagedModelGate) -> EmbeddingPluginRegistry:
    factories: list[Callable[[], EmbeddingPlugin]] = [
        ep.load() for ep in entry_points(group=EMBEDDING_ENTRY_POINT_GROUP)
    ]
    plugins = [*builtin_embedding_plugins(outbound), *(f() for f in factories)]
    return EmbeddingPluginRegistry([*plugins, ManagedEmbeddingPlugin(EmbeddingPluginRegistry(plugins), gate)])


class RerankPluginRegistry:
    """Invariant: plugin names are unique; a duplicate fails at startup instead of shadowing silently."""

    def __init__(self, plugins: Iterable[RerankPlugin]) -> None:
        self._plugins: dict[str, RerankPlugin] = {}
        for plugin in plugins:
            name = plugin.manifest.name
            if name in self._plugins:
                raise ValueError(f"duplicate rerank plugin name: {name}")
            self._plugins[name] = plugin

    def all(self) -> list[RerankPlugin]:
        return list(self._plugins.values())

    def find(self, name: str) -> RerankPlugin | None:
        return self._plugins.get(name)


def builtin_rerank_plugins(outbound: OutboundHttp) -> list[RerankPlugin]:
    return [openrouter_rerank_plugin(outbound), openai_compatible_rerank_plugin(outbound)]


def build_rerank_registry(outbound: OutboundHttp, gate: ManagedModelGate) -> RerankPluginRegistry:
    factories: list[Callable[[], RerankPlugin]] = [ep.load() for ep in entry_points(group=RERANK_ENTRY_POINT_GROUP)]
    plugins = [*builtin_rerank_plugins(outbound), *(f() for f in factories)]
    return RerankPluginRegistry([*plugins, ManagedRerankPlugin(RerankPluginRegistry(plugins), gate)])


class ToolCatalog:
    """Invariant: plugin names are unique, and so are tool names across every plugin; a duplicate
    fails at startup instead of shadowing silently."""

    def __init__(self, plugins: Iterable[ToolPlugin]) -> None:
        self._plugins: dict[str, ToolPlugin] = {}
        self._owners: dict[str, ToolPlugin] = {}
        for plugin in plugins:
            name = plugin.manifest.name
            if name in self._plugins:
                raise ValueError(f"duplicate tool plugin name: {name}")
            self._plugins[name] = plugin
            for spec in plugin.manifest.tools:
                if spec.name in self._owners:
                    raise ValueError(f"duplicate tool name: {spec.name}")
                self._owners[spec.name] = plugin

    def all(self) -> list[ToolPlugin]:
        return list(self._plugins.values())

    def get(self, name: str) -> ToolPlugin:
        plugin = self._plugins.get(name)
        if plugin is None:
            raise UnknownToolPluginError
        return plugin

    def plugin_of(self, tool: str) -> ToolPlugin:
        plugin = self._owners.get(tool)
        if plugin is None:
            raise UnknownToolError
        return plugin


@dataclass(frozen=True, slots=True)
class ToolPorts:
    """What the native tools are built on."""

    outbound: GuardedOutboundHttp
    knowledge: AppKnowledgeSearch
    code: CodeRunner
    download_max_bytes: int
    admin: Callable[[], AdminToolService] | None = None
    """The admin tools' service once startup finished; None leaves the admin tools out."""


def builtin_tool_plugins(ports: ToolPorts) -> list[ToolPlugin]:
    """The native tools of specs P3-02, P3-05, P4-01, and P4-02."""
    outbound = ports.outbound
    admin = [AdminToolPlugin(ports.admin)] if ports.admin is not None else []
    return [
        *admin,
        TimeToolPlugin(),
        WebToolPlugin(outbound, ports.download_max_bytes),
        tavily_plugin(outbound),
        brave_plugin(outbound),
        searxng_plugin(outbound),
        WikipediaToolPlugin(outbound),
        KnowledgeToolPlugin(ports.knowledge),
        MathToolPlugin(),
        AskToolPlugin(),
        CodeToolPlugin(ports.code),
        EmailToolPlugin(guarded_connect(outbound)),
    ]


def build_tool_catalog(ports: ToolPorts) -> ToolCatalog:
    factories: list[Callable[[], ToolPlugin]] = [ep.load() for ep in entry_points(group=TOOL_ENTRY_POINT_GROUP)]
    return ToolCatalog([*builtin_tool_plugins(ports), *(f() for f in factories)])


class SandboxCatalog:
    """Invariant: plugin names are unique; a duplicate fails at startup instead of shadowing silently."""

    def __init__(self, plugins: Iterable[CodeSandbox]) -> None:
        self._plugins: dict[str, CodeSandbox] = {}
        for plugin in plugins:
            name = plugin.manifest.name
            if name in self._plugins:
                raise ValueError(f"duplicate code sandbox plugin name: {name}")
            self._plugins[name] = plugin

    def all(self) -> list[CodeSandbox]:
        return list(self._plugins.values())

    def get(self, name: str) -> CodeSandbox:
        plugin = self._plugins.get(name)
        if plugin is None:
            raise UnknownSandboxProviderError
        return plugin


def build_sandbox_catalog(monty: MontySandbox, proxy_url: str | None) -> SandboxCatalog:
    factories: list[Callable[[], CodeSandbox]] = [
        ep.load() for ep in entry_points(group=CODE_SANDBOX_ENTRY_POINT_GROUP)
    ]
    return SandboxCatalog([monty, E2BSandbox(proxy_url), *(f() for f in factories)])
