"""OpenAI, and any OpenAI-compatible endpoint through an optional base URL (for example a local server)."""

from typing import override

import httpx
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from enums.providers import FieldType
from providers.model.base import PydanticAIModelPlugin
from services.providers.contracts import CredentialValues, FormField, ModelPluginManifest

MANIFEST = ModelPluginManifest(
    name="openai",
    label="OpenAI",
    description="OpenAI models, or any OpenAI-compatible endpoint when a base URL is set.",
    credential_schema=(
        FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True, placeholder="sk-..."),
        FormField(
            name="base_url",
            label="Base URL",
            type=FieldType.TEXT,
            placeholder="https://api.openai.com/v1",
            help="Leave empty for OpenAI. Set it for an OpenAI-compatible server.",
        ),
    ),
    model_placeholder="gpt-6-luna",
    suggested_models=(
        "gpt-6.3-astra",
        "gpt-6.2-sol",
        "gpt-6.1-terra",
        "gpt-6-luna",
    ),
)


class OpenAIModelPlugin(PydanticAIModelPlugin):
    @property
    @override
    def manifest(self) -> ModelPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: CredentialValues, model: str, http_client: httpx.AsyncClient) -> Model:
        provider = OpenAIProvider(
            api_key=credentials["api_key"], base_url=credentials.get("base_url") or None, http_client=http_client
        )
        return OpenAIChatModel(model, provider=provider)
