"""Earlier turns that fit a token budget (spec P4-15)."""

from enums.chat import ToolCallStatus
from services.chat.contracts import ToolCallRecord, Turn
from services.chat.memory import TOOL_RESULT_CHARS, memory_budget, reduced, remembered, shortened_summary, to_summarize


def call(tool: str = "list_jobs", result: str = "r" * 10, status: ToolCallStatus = ToolCallStatus.SUCCEEDED):
    return ToolCallRecord(
        call_id="c1", tool=tool, arguments={}, status=status, result=result, error_code=None, latency_ms=1
    )


def test_the_budget_never_takes_more_than_half_of_the_window() -> None:
    assert memory_budget(32_000, 1_050_000) == 32_000
    assert memory_budget(32_000, 8_192) == 4_096


def test_the_newest_turns_that_fit_are_kept_in_order() -> None:
    turns = [Turn(f"q{n}" * 5, "a" * 10) for n in range(5)]

    assert remembered(turns, set(), 45, len) == turns[-2:]
    assert remembered(turns, set(), 1000, len) == turns
    assert remembered([], set(), 1000, len) == []


def test_only_results_of_attached_tools_are_kept_and_never_knowledge() -> None:
    failed = call("send", status=ToolCallStatus.FAILED)
    calls = (call("list_jobs"), call("detached"), call("search_knowledge"), call("read_document_context"), failed)

    [turn] = remembered([Turn("q", "a", calls)], {"list_jobs", "search_knowledge", "send"}, 1000, len)

    assert [kept.tool for kept in turn.tool_calls] == ["list_jobs"]


def test_a_long_tool_result_is_cut() -> None:
    [turn] = remembered([Turn("q", "a", (call(result="x" * 9000),))], {"list_jobs"}, 100_000, len)

    assert turn.tool_calls[0].result.startswith("x" * TOOL_RESULT_CHARS + "\n[result cut")


def test_a_turn_loses_its_tool_results_before_it_is_left_out_and_older_turns_lose_theirs_too() -> None:
    big, small = call(result="x" * 500), call(result="x")
    turns = [Turn("q0", "a0", (small,)), Turn("q1", "a1", (big,)), Turn("q2", "a2", (small,))]

    kept = remembered(turns, {"list_jobs"}, 100, len)

    assert [(turn.query, len(turn.tool_calls)) for turn in kept] == [("q0", 0), ("q1", 0), ("q2", 1)]


def test_the_newest_turn_is_cut_when_it_is_too_long_alone() -> None:
    [turn] = remembered([Turn("old", "old"), Turn("q" * 9000, "a" * 9000)], set(), 1000, len)

    assert turn.query.startswith("qqq")
    assert turn.answer.startswith("aaa")
    assert len(turn.query) + len(turn.answer) <= 1000


def test_nothing_is_summarized_while_there_is_room() -> None:
    turns = [Turn("q" * 5, "a" * 5) for _ in range(8)]

    assert to_summarize(turns, 0, 100, len) == []
    assert to_summarize(turns, 1, 100, len) == turns[:4]


def test_many_short_turns_are_summarized_before_they_pass_the_limit_that_is_read() -> None:
    turns = [Turn("q", "a") for _ in range(161)]

    assert to_summarize(turns[1:], 0, 100_000, len) == []
    assert len(to_summarize(turns, 0, 100_000, len)) == 81


def test_the_newest_turn_is_never_summarized() -> None:
    assert to_summarize([Turn("q" * 500, "a")], 0, 100, len) == []
    assert to_summarize([Turn("old", "a"), Turn("q" * 500, "a")], 0, 100, len) == [Turn("old", "a")]


def test_a_summary_and_the_kept_turns_do_not_ask_for_another_summary() -> None:
    kept = [Turn("q" * 5, "a" * 5) for _ in range(4)]
    summary = shortened_summary("s" * 500, 100, len)

    assert 20 <= len(summary) <= 25
    assert to_summarize(kept, len(summary), 100, len) == []


def test_a_refused_conversation_is_reduced_to_a_quarter_with_its_newest_turn() -> None:
    turns = [Turn("q" * 10, "a" * 10) for _ in range(9)] + [Turn("newest", "a" * 14)]

    summary, kept = reduced("s" * 40, turns, len)

    assert 0 < len(summary) <= 15
    assert kept[-1] == turns[-1]
    assert len(summary) + sum(len(turn.query) + len(turn.answer) for turn in kept) <= 60
