"""Multi-turn query rewriting before automatic retrieval (spec P1-later-04).

Rewrites ambiguous follow-ups ("ông ấy còn sống không?", "what about the second tier?") into a
standalone search query using recent conversation turns. Turn 1 (empty history) never calls the
model, and any model error or timeout falls back silently to the raw user query.
"""

import logging
from collections.abc import Mapping, Sequence

from services.chat.contracts import (
    ChatConfig,
    ChatModelError,
    ChatModelRunner,
    ModelRequest,
    RunnerEvent,
    TextChunk,
    Turn,
)

logger = logging.getLogger(__name__)

REWRITE_HISTORY_TURNS = 4
REWRITE_MESSAGE_MAX_CHARS = 500
REWRITE_MAX_OUTPUT_CHARS = 300
REWRITE_TEMPERATURE = 0.0
REWRITE_MAX_TOKENS = 128
REWRITE_TIMEOUT_SECONDS = 8.0
REWRITE_SYSTEM_PROMPT = (
    "Rewrite the latest user message into a single self-contained search query for knowledge retrieval. "
    "Resolve pronouns and references using the conversation history. Keep the same language as the user's "
    "message. Do not answer the question and do not add commentary. Output only the search query."
)


def rewrite_query(
    runner: ChatModelRunner,
    config: ChatConfig,
    credentials: Mapping[str, str],
    history: Sequence[Turn],
    query: str,
) -> str:
    """Return a standalone search query, or `query` unchanged when history is empty or rewriting fails."""
    if not history or not query.strip():
        return query
    recent = history[-REWRITE_HISTORY_TURNS:]
    lines: list[str] = ["Conversation history:"]
    for turn in recent:
        lines.extend(
            (
                f"User: {_clip(turn.query, REWRITE_MESSAGE_MAX_CHARS)}",
                f"Assistant: {_clip(turn.answer, REWRITE_MESSAGE_MAX_CHARS)}",
            )
        )
    lines.append(f"\nLatest user message: {query.strip()}")
    request = ModelRequest(
        provider=config.provider,
        model=config.model,
        credentials=credentials,
        system_prompt=REWRITE_SYSTEM_PROMPT,
        history=[],
        question="\n".join(lines),
        temperature=REWRITE_TEMPERATURE,
        max_tokens=REWRITE_MAX_TOKENS,
        timeout_seconds=REWRITE_TIMEOUT_SECONDS,
    )
    parts: list[str] = []

    def _collect(event: RunnerEvent) -> bool:
        if isinstance(event, TextChunk):
            parts.append(event.text)
        return True

    try:
        runner.run(request, _collect)
    except (ChatModelError, TimeoutError, OSError) as error:
        logger.warning("Query rewrite failed; falling back to raw query: %s", error)
        return query
    rewritten = " ".join("".join(parts).strip().strip("\"'").split())
    if not rewritten:
        return query
    result = rewritten[:REWRITE_MAX_OUTPUT_CHARS]
    logger.debug("Rewrote follow-up query for retrieval (chars=%d->%d)", len(query), len(result))
    return result


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit].rstrip() + "…"
