"""Token estimates for text that is not sent yet."""

from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai_harness.compaction import estimate_token_count


def estimate_tokens(text: str) -> int:
    """An estimate for any model, without a request; non-Latin scripts count higher than English prose."""
    return estimate_token_count([ModelRequest(parts=[UserPromptPart(content=text)])])
