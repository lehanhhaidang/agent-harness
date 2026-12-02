"""Shared behavior of model plugins built on Pydantic AI providers.

A plugin subclass declares its manifest and how to build a Pydantic AI model from
credentials. This base class implements the connection check and translates
provider failures into `ProviderErrorKind` categories.
"""

from abc import ABC, abstractmethod

from pydantic_ai import Agent
from pydantic_ai.exceptions import AgentRunError, ModelAPIError, ModelHTTPError, UsageLimitExceeded
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from enums.providers import ProviderErrorKind
from services.providers.contracts import ConnectionCheck, CredentialValues, ModelPluginManifest

CHECK_PROMPT = "Reply with OK."
CHECK_TIMEOUT_SECONDS = 20.0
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
    ProviderErrorKind.UNAVAILABLE: "The provider could not be reached.",
}


def classify_model_error(error: Exception) -> ProviderErrorKind:
    """Map a Pydantic AI failure to a category. Unknown failures count as `UNAVAILABLE`."""
    if not isinstance(error, ModelHTTPError):
        return ProviderErrorKind.UNAVAILABLE
    details = f"{error.provider_error_code or ''} {error.provider_error_type or ''} {error.body or ''}".lower()
    if error.status_code == 429 and any(marker in details for marker in QUOTA_MARKERS):
        return ProviderErrorKind.QUOTA
    if error.status_code >= 500:
        return ProviderErrorKind.UNAVAILABLE
    return _STATUS_KINDS.get(error.status_code, ProviderErrorKind.INVALID_REQUEST)


def failed_check(kind: ProviderErrorKind) -> ConnectionCheck:
    return ConnectionCheck(ok=False, error_kind=kind, message=_MESSAGES[kind])


class PydanticAIModelPlugin(ABC):
    @property
    @abstractmethod
    def manifest(self) -> ModelPluginManifest: ...

    @abstractmethod
    def build_model(self, credentials: CredentialValues, model: str) -> Model:
        """A Pydantic AI model for these credentials. Must not make network calls."""

    def check_connection(self, credentials: CredentialValues, model: str) -> ConnectionCheck:
        """One minimal request (a few output tokens). Never raises for provider failures."""
        if not model:
            return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.INVALID_REQUEST, message="Enter a model id.")
        agent = Agent(self.build_model(credentials, model))
        try:
            agent.run_sync(
                CHECK_PROMPT,
                model_settings={"max_tokens": 5},
                usage_limits=UsageLimits(request_limit=1),
                timeout=CHECK_TIMEOUT_SECONDS,
            )
        except UsageLimitExceeded:
            return ConnectionCheck(ok=True)
        except (ModelAPIError, AgentRunError, TimeoutError, OSError) as error:
            return failed_check(classify_model_error(error))
        return ConnectionCheck(ok=True)
