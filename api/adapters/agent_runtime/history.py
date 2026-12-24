"""Earlier turns and their summary as Pydantic AI messages (spec P4-15)."""

from collections.abc import Sequence

from pydantic_ai.messages import (
    CompactionPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from domain.prompts.tool_results import tool_result_block
from services.chat.contracts import Turn


def history_messages(turns: Sequence[Turn], *, with_tools: bool, summary: str = "") -> list[ModelMessage]:
    """Earlier turns in no provider's own form. Call ids are new ones: each provider has its own format, and the
    app's model may have changed since. The summary is sent as conversation content, never as instructions."""
    messages: list[ModelMessage] = [ModelRequest(parts=[CompactionPart(content=summary)])] if summary else []
    for number, turn in enumerate(turns):
        messages.append(ModelRequest(parts=[UserPromptPart(content=turn.query)]))
        calls = [(f"h{number}_{index}", call) for index, call in enumerate(turn.tool_calls)] if with_tools else []
        if calls:
            asked = [ToolCallPart(call.tool, dict(call.arguments), tool_call_id=call_id) for call_id, call in calls]
            results = [
                ToolReturnPart(call.tool, tool_result_block(call.tool, call.result), tool_call_id=call_id)
                for call_id, call in calls
            ]
            messages.extend([ModelResponse(parts=asked), ModelRequest(parts=results)])
        if turn.answer:  # a message that answered a workflow's question has none, and models refuse an empty one
            messages.append(ModelResponse(parts=[TextPart(content=turn.answer)]))
    return messages
