"""OpenRouter: many vendors' models behind one API key."""

from typing import override

import httpx
from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from enums.providers import FieldType
from providers.model.base import PydanticAIModelPlugin
from services.providers.contracts import CredentialValues, FormField, ModelPluginManifest

MANIFEST = ModelPluginManifest(
    name="openrouter",
    label="OpenRouter",
    description="Models from many vendors through OpenRouter.",
    credential_schema=(
        FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True, placeholder="sk-or-..."),
    ),
    model_placeholder="openai/gpt-6-luna",
    suggested_models=(
        "openai/gpt-6.2-sol",
        "openai/gpt-6-luna",
        "anthropic/claude-sonnet-5-5",
        "anthropic/claude-haiku-5-5",
    ),
)


class OpenRouterModelPlugin(PydanticAIModelPlugin):
    @property
    @override
    def manifest(self) -> ModelPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: CredentialValues, model: str, http_client: httpx.AsyncClient) -> Model:
        provider = OpenRouterProvider(api_key=credentials["api_key"], http_client=http_client)
        return OpenRouterModel(model, provider=provider)
