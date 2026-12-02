"""Anthropic. Untested against the live API until a key is available."""

from typing import override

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
)


class AnthropicModelPlugin(PydanticAIModelPlugin):
    @property
    @override
    def manifest(self) -> ModelPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: CredentialValues, model: str) -> Model:
        return AnthropicModel(model, provider=AnthropicProvider(api_key=credentials["api_key"]))
