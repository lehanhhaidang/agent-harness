"""What every model call of the evaluation slice shares: counting usage and telling provider errors apart."""

from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.usage import RunUsage

from enums.providers import ProviderErrorKind
from providers.model.base import classify_model_error
from services.evaluation.contracts import JudgeUsage, ScoringCallError


class UsageCounter:
    """Adds up judge usage across concurrent calls (one event loop, so no lock is needed)."""

    def __init__(self) -> None:
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def add(self, usage: RunUsage) -> None:
        self.requests += usage.requests
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens

    def snapshot(self) -> JudgeUsage:
        return JudgeUsage(self.requests, self.input_tokens, self.output_tokens)


def judge_error(error: Exception) -> ScoringCallError:
    """Rate limits, timeouts, and server errors are retryable; bad requests and malformed output are not."""
    kind = classify_model_error(error)
    retryable = kind is ProviderErrorKind.RATE_LIMIT or (
        kind is ProviderErrorKind.UNAVAILABLE and not isinstance(error, UnexpectedModelBehavior)
    )
    return ScoringCallError("judge", kind, retryable=retryable)
