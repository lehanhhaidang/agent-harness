"""Anthropic. Untested against the live API until a key is available."""

from typing import override

import httpx
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.providers.anthropic import AnthropicProvider

from enums.providers import FieldType
from providers.model.base import PydanticAIModelPlugin
from services.providers.contracts import CredentialValues, FormField, ModelPluginManifest

MANIFEST = ModelPluginManifest(
    name="anthropic",
    label="Anthropic",
    description="Claude models from Anthropic.",
    credential_schema=(
        FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True, placeholder="sk-ant-..."),
    ),
    model_placeholder="claude-haiku-5-5",
    suggested_models=(
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
    ),
)


class AnthropicModelPlugin(PydanticAIModelPlugin):
    @property
    @override
    def manifest(self) -> ModelPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: CredentialValues, model: str, http_client: httpx.AsyncClient) -> Model:
        # The Anthropic SDK only accepts an httpx2 client, so `http_client` is not used. Safe because the
        # endpoint is fixed (api.anthropic.com); add a base URL field only together with a guarded client.
        del http_client
        return AnthropicModel(model, provider=AnthropicProvider(api_key=credentials["api_key"]))
