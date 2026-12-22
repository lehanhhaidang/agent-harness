"""What earlier turns a prompt carries, within a token budget (spec P4-15)."""

import json
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace

from domain.prompts.tool_results import cut
from enums.chat import ToolCallStatus
from services.chat.contracts import ToolCallRecord, Turn

MAX_TURNS = 200
"""Earlier turns read from the database for one run."""
TOOL_RESULT_CHARS = 4000
KNOWLEDGE_TOOLS = frozenset({"search_knowledge", "read_document_context"})
"""Never remembered: knowledge is searched again, so the caller's current access applies."""

SUMMARIZE_ABOVE = 0.8
"""Share of the budget, or of `MAX_TURNS`, that the summary and the turns after it may fill before older turns are
summarized."""
KEEP_AFTER_SUMMARY = 0.4
"""Share of the budget, or of `MAX_TURNS`, that stays as whole turns."""
SUMMARY_SHARE = 0.25
"""Share of the budget a summary may take. With `KEEP_AFTER_SUMMARY` it stays below `SUMMARIZE_ABOVE`, or every
answer would start another summary."""

OVERFLOW_DIVISOR = 4

TokenCounter = Callable[[str], int]


def memory_budget(memory_tokens: int, context_window: int) -> int:
    """Half of the window stays free for the prompt, tools, knowledge, the question, and the answer."""
    return min(memory_tokens, context_window // 2)


def remembered(turns: Sequence[Turn], tools: Collection[str] | None, budget: int, count: TokenCounter) -> list[Turn]:
    """The newest `turns` (given oldest first) that fit `budget`, with results of the still attached `tools`
    (None: of any tool).

    From the first turn that only fits without its tool results, older turns lose theirs too. The newest turn is
    always kept, cut when it is too long on its own.
    """
    kept: list[Turn] = []
    left = budget
    with_tools = True
    for original in reversed(turns):
        turn = replace(original, tool_calls=_usable(original.tool_calls, tools) if with_tools else ())
        cost = _cost(turn, count)
        if cost > left and turn.tool_calls:
            with_tools = False
            turn = replace(turn, tool_calls=())
            cost = _cost(turn, count)
        if cost > left:
            if not kept:
                kept.append(_shortened(turn, budget, count))
            break
        kept.append(turn)
        left -= cost
    kept.reverse()
    return kept


def to_summarize(turns: Sequence[Turn], summary_tokens: int, budget: int, count: TokenCounter) -> list[Turn]:
    """The older `turns` (given oldest first) to summarize now; empty while there is room. The newest turn is never
    among them."""
    costs = [_cost(replace(turn, tool_calls=_usable(turn.tool_calls, None)), count) for turn in turns]
    if summary_tokens + sum(costs) <= budget * SUMMARIZE_ABOVE and len(turns) <= MAX_TURNS * SUMMARIZE_ABOVE:
        return []
    kept, used = 0, 0
    for cost in reversed(costs):
        used += cost
        if kept and (used > budget * KEEP_AFTER_SUMMARY or kept >= MAX_TURNS * KEEP_AFTER_SUMMARY):
            break
        kept += 1
    return list(turns[: len(turns) - kept])


def summary_budget(budget: int) -> int:
    return int(budget * SUMMARY_SHARE)


def shortened_summary(summary: str, budget: int, count: TokenCounter) -> str:
    """`summary` cut to its share of `budget`, which shrinks when the app moves to a smaller model."""
    allowed, tokens = summary_budget(budget), count(summary)
    while tokens > allowed and summary:
        summary = summary[: int(len(summary) * allowed / tokens * 0.95)]
        tokens = count(summary)
    return summary


def reduced(summary: str, turns: Sequence[Turn], count: TokenCounter) -> tuple[str, list[Turn]]:
    """What is left of an earlier conversation the model refused as too long: a quarter of its tokens."""
    tokens = (count(summary) if summary else 0) + sum(_cost(turn, count) for turn in turns)
    budget = tokens // OVERFLOW_DIVISOR
    summary = shortened_summary(summary, budget, count)
    return summary, remembered(turns, None, budget - (count(summary) if summary else 0), count)


def _usable(calls: Sequence[ToolCallRecord], tools: Collection[str] | None) -> tuple[ToolCallRecord, ...]:
    return tuple(
        replace(call, result=cut(call.result, TOOL_RESULT_CHARS))
        for call in calls
        if call.status is ToolCallStatus.SUCCEEDED
        and (tools is None or call.tool in tools)
        and call.tool not in KNOWLEDGE_TOOLS
    )


def _cost(turn: Turn, count: TokenCounter) -> int:
    calls = sum(
        count(call.tool) + count(json.dumps(dict(call.arguments), ensure_ascii=False, default=str)) + count(call.result)
        for call in turn.tool_calls
    )
    return count(turn.query) + count(turn.answer) + calls


def _shortened(turn: Turn, budget: int, count: TokenCounter) -> Turn:
    limit = max(len(turn.query), len(turn.answer))
    while limit > 1:
        limit //= 2
        shorter = replace(turn, query=cut(turn.query, limit), answer=cut(turn.answer, limit))
        if _cost(shorter, count) <= budget:
            return shorter
    return replace(turn, query=turn.query[:1], answer=turn.answer[:1])
