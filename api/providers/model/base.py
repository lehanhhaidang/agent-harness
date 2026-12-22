"""Shared behavior of model plugins built on Pydantic AI providers.

A plugin subclass declares its manifest and how to build a Pydantic AI model from
credentials and an HTTP client. This base class implements the connection check and
translates provider failures into `ProviderErrorKind` categories.

The HTTP client comes from the guarded `OutboundHttp`, so an admin-set base URL cannot
reach internal addresses. The caller owns the client: it is opened and closed around
one run, inside the event loop that uses it.
"""

import asyncio
from abc import ABC, abstractmethod

import httpx
from genai_prices.data_snapshot import get_snapshot
from pydantic_ai import Agent
from pydantic_ai.exceptions import (
    AgentRunError,
    ModelAPIError,
    ModelContextWindowExceededError,
    ModelHTTPError,
    UsageLimitExceeded,
)
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from enums.providers import ProviderErrorKind
from libs.outbound_http import OutboundHttp, OutboundRefusedError, blocked_by_policy
from services.providers.contracts import ConnectionCheck, CredentialValues, ModelPluginManifest

CHECK_PROMPT = "Reply with OK."
CHECK_TIMEOUT_SECONDS = 20.0
CHECK_MAX_TOKENS = 16
"""The least the OpenAI Responses API accepts."""
QUOTA_MARKERS = ("quota", "credit", "billing", "insufficient")

_STATUS_KINDS: dict[int, ProviderErrorKind] = {
    400: ProviderErrorKind.INVALID_REQUEST,
    401: ProviderErrorKind.AUTH,
    402: ProviderErrorKind.QUOTA,
    403: ProviderErrorKind.AUTH,
    404: ProviderErrorKind.INVALID_REQUEST,
    422: ProviderErrorKind.INVALID_REQUEST,
    429: ProviderErrorKind.RATE_LIMIT,
}

_MESSAGES: dict[ProviderErrorKind, str] = {
    ProviderErrorKind.AUTH: "The provider rejected the credentials.",
    ProviderErrorKind.RATE_LIMIT: "The provider is rate limiting requests. Try again shortly.",
    ProviderErrorKind.QUOTA: "The provider account has no remaining quota or credit.",
    ProviderErrorKind.INVALID_REQUEST: "The provider rejected the request. Check the model id.",
    ProviderErrorKind.CONTEXT_TOO_LONG: "The text is longer than the model accepts.",
    ProviderErrorKind.UNAVAILABLE: "The provider could not be reached.",
    ProviderErrorKind.BLOCKED_ADDRESS: "This address is not allowed: it points to a private or internal network.",
}


def classify_model_error(error: Exception) -> ProviderErrorKind:
    """Map a Pydantic AI failure to a category. Unknown failures count as `UNAVAILABLE`."""
    if blocked_by_policy(error):
        return ProviderErrorKind.BLOCKED_ADDRESS
    if isinstance(error, ModelContextWindowExceededError):
        return ProviderErrorKind.CONTEXT_TOO_LONG
    if not isinstance(error, ModelHTTPError):
        return ProviderErrorKind.UNAVAILABLE
    details = f"{error.provider_error_code or ''} {error.provider_error_type or ''} {error.body or ''}".lower()
    if error.status_code == 429 and any(marker in details for marker in QUOTA_MARKERS):
        return ProviderErrorKind.QUOTA
    if error.status_code >= 500:
        return ProviderErrorKind.UNAVAILABLE
    return _STATUS_KINDS.get(error.status_code, ProviderErrorKind.INVALID_REQUEST)


def error_message(kind: ProviderErrorKind) -> str:
    """Admin-facing text for a provider error category."""
    return _MESSAGES[kind]


def failed_check(kind: ProviderErrorKind) -> ConnectionCheck:
    return ConnectionCheck(ok=False, error_kind=kind, message=error_message(kind))


def registered_context_window(provider: str, model: str) -> int | None:
    """From the model registry Pydantic AI ships with; it does not know every model."""
    try:
        _, info = get_snapshot().find_provider_model(
            model_ref=model, provider=None, provider_id=provider, provider_api_url=None
        )
    except LookupError:
        return None
    window = info.context_window
    return window if window and window > 0 else None


class PydanticAIModelPlugin(ABC):
    def __init__(self, outbound: OutboundHttp) -> None:
        self._outbound = outbound

    @property
    @abstractmethod
    def manifest(self) -> ModelPluginManifest: ...

    @abstractmethod
    def build_model(self, credentials: CredentialValues, model: str, http_client: httpx.AsyncClient) -> Model:
        """A Pydantic AI model for these credentials, sending through `http_client`. Must not make network calls.

        A plugin whose SDK cannot take this client must only call a fixed endpoint, never an admin-set URL.
        """

    def context_window(self, model: str) -> int | None:
        """The most tokens `model` accepts, or None when unknown. Never raises."""
        return registered_context_window(self.manifest.name, model)

    def check_connection(self, credentials: CredentialValues, model: str) -> ConnectionCheck:
        """One minimal request (a few output tokens). Never raises for provider failures."""
        if not model:
            return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.INVALID_REQUEST, message="Enter a model id.")
        try:
            asyncio.run(self._send_check(credentials, model))
        except UsageLimitExceeded:
            return ConnectionCheck(ok=True)
        except (ModelAPIError, AgentRunError, TimeoutError, OSError, OutboundRefusedError) as error:
            return failed_check(classify_model_error(error))
        return ConnectionCheck(ok=True)

    async def _send_check(self, credentials: CredentialValues, model: str) -> None:
        async with self._outbound.async_client() as http_client:
            agent = Agent(self.build_model(credentials, model, http_client))
            await agent.run(
                CHECK_PROMPT,
                model_settings={"max_tokens": CHECK_MAX_TOKENS},
                usage_limits=UsageLimits(request_limit=1),
                timeout=CHECK_TIMEOUT_SECONDS,
            )
