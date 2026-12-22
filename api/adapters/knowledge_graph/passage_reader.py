"""`PassageReader` over the chat model runner: one question, no tools, no history."""

import logging
import secrets
import time
from collections.abc import Callable, Mapping
from typing import Protocol

from adapters.knowledge_graph.lightrag_engine import Reply
from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId
from services.chat.contracts import ChatModelError, ChatModelRunner, ModelRequest, RunnerEvent, TextChunk
from services.knowledge_graph.contracts import GraphEngineError, GraphSpace

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 180.0
ATTEMPTS = 4
FIRST_WAIT_SECONDS = 5.0
RETRYABLE = frozenset({ProviderErrorKind.RATE_LIMIT, ProviderErrorKind.UNAVAILABLE})

MESSAGES: Mapping[ProviderErrorKind, str] = {
    ProviderErrorKind.AUTH: "The model provider refused the saved credentials.",
    ProviderErrorKind.RATE_LIMIT: "The model provider's rate limit was reached. Try building it again later.",
    ProviderErrorKind.QUOTA: "The model provider's quota is used up.",
    ProviderErrorKind.CONTEXT_TOO_LONG: "A passage is too long for this model.",
}
OTHER_FAILURE = "The model provider could not answer. Try building it again."
NO_CREDENTIALS = "The model provider has no saved credentials."


class Credentials(Protocol):
    def decrypted_credentials(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None: ...


class ChatPassageReader:
    def __init__(
        self, runner: ChatModelRunner, credentials: Credentials, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self._runner = runner
        self._credentials = credentials
        self._sleep = sleep

    def ask(self, space: GraphSpace, system_prompt: str, prompt: str) -> Reply:
        provider = space.settings.provider or ""
        credentials = self._credentials.decrypted_credentials(space.workspace_id, provider)
        if credentials is None:
            raise GraphEngineError(NO_CREDENTIALS)
        request = ModelRequest(
            provider=provider,
            model=space.settings.model or "",
            credentials=credentials,
            system_prompt=system_prompt,
            history=[],
            question=prompt,
            timeout_seconds=TIMEOUT_SECONDS,
        )
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._once(request)
            except ChatModelError as error:
                if error.kind not in RETRYABLE or attempt == ATTEMPTS:
                    raise GraphEngineError(MESSAGES.get(error.kind, OTHER_FAILURE)) from error
                logger.warning("reading a passage for a graph failed (%s), attempt %s", error.kind.value, attempt)
            self._sleep(FIRST_WAIT_SECONDS * 2 ** (attempt - 1) * (1 + secrets.randbelow(50) / 100))
        raise GraphEngineError(OTHER_FAILURE)

    def _once(self, request: ModelRequest) -> Reply:
        parts: list[str] = []

        def collect(event: RunnerEvent) -> bool:
            if isinstance(event, TextChunk):
                parts.append(event.text)
            return True

        usage = self._runner.run(request, collect).usage
        return Reply("".join(parts), usage.input_tokens, usage.output_tokens)
