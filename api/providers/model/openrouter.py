"""OpenRouter: many vendors' models behind one API key."""

import logging
import threading
import time
from typing import override

import httpx
from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from enums.providers import FieldType
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.model.base import PydanticAIModelPlugin
from services.providers.contracts import CredentialValues, FormField, ModelPluginManifest

logger = logging.getLogger(__name__)

MODELS_URL = "https://openrouter.ai/api/v1/models"
MODELS_TIMEOUT_SECONDS = 2.0
MODELS_FRESH_SECONDS = 24 * 60 * 60
MODELS_RETRY_SECONDS = 5 * 60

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
    def __init__(self, outbound: OutboundHttp) -> None:
        super().__init__(outbound)
        self._windows: dict[str, int] = {}
        self._read_again_at: float | None = None
        self._reading = threading.Lock()

    @property
    @override
    def manifest(self) -> ModelPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: CredentialValues, model: str, http_client: httpx.AsyncClient) -> Model:
        provider = OpenRouterProvider(api_key=credentials["api_key"], http_client=http_client)
        return OpenRouterModel(model, provider=provider)

    @override
    def context_window(self, model: str) -> int | None:
        """From OpenRouter's public model list, kept for a day; the registry misses most of its models."""
        if (self._read_again_at is None or time.monotonic() >= self._read_again_at) and self._reading.acquire(
            blocking=False
        ):
            try:
                self._read_windows()
            finally:
                self._reading.release()
        return self._windows.get(model) or super().context_window(model)

    def _read_windows(self) -> None:
        """A failed read keeps what is known and waits before the next one, so chats are not slowed down."""
        self._read_again_at = time.monotonic() + MODELS_RETRY_SECONDS
        try:
            with self._outbound.client() as client:
                response = client.get(MODELS_URL, timeout=MODELS_TIMEOUT_SECONDS)
                response.raise_for_status()
                found = {item["id"]: item.get("context_length") for item in response.json()["data"]}
        except (httpx.HTTPError, OSError, OutboundRefusedError, ValueError, KeyError, TypeError) as error:
            logger.warning("OpenRouter's model list could not be read: %s", type(error).__name__)
            return
        self._windows = {name: window for name, window in found.items() if isinstance(window, int) and window > 0}
        self._read_again_at = time.monotonic() + MODELS_FRESH_SECONDS
