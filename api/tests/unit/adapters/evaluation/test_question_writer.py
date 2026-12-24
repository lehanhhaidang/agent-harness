"""The two model calls of a generated question, on a scripted model."""

import json
from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from adapters.evaluation.question_writer import PydanticAIQuestionWriter
from adapters.evaluation.ragas.orchestration import RetryPolicy
from enums.evaluation import QuestionKind
from enums.providers import ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.evaluation.contracts import JudgeModel, ScoringCallError
from services.evaluation.generation_contracts import Passage
from services.evaluation.run_contracts import Question
from services.knowledge.contracts import SegmentId

MODEL = JudgeModel("openai", "gpt-test", {"api_key": "k"})
PASSAGE = Passage(SegmentId(UUID(int=1)), "leave.pdf", "Leave > Annual", "Staff get 12 days {of} leave.")
ASKED = Question("How many days of leave?", "12 days.")
Answer = Callable[[list[ModelMessage], AgentInfo], ModelResponse]


def writer(*answers: Answer | dict[str, Any] | int) -> tuple[PydanticAIQuestionWriter, list[str]]:
    """Each call takes the next answer: arguments of the output, an HTTP status, or a function."""
    left, seen = list(answers), []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(f"{info.instructions}\n{messages[-1]}")
        answer = left.pop(0)
        if isinstance(answer, int):
            raise ModelHTTPError(answer, "gpt-test", {})
        if isinstance(answer, dict):
            return ModelResponse([ToolCallPart(info.output_tools[0].name, json.dumps(answer))])
        return answer(messages, info)

    async def no_wait(_: float) -> None:
        return None

    policy = RetryPolicy(timeout_seconds=5, backoff_seconds=(0, 0))
    return PydanticAIQuestionWriter(
        lambda *_: FunctionModel(respond), GuardedOutboundHttp(OutboundPolicy()), policy, no_wait
    ), seen


def _written(*, usable: bool = True) -> dict[str, Any]:
    return {"usable": usable, "question": ASKED.question, "expected_answer": ASKED.expected_answer}


def test_a_question_is_written_from_the_passage_and_what_the_agent_is_for() -> None:
    writes, seen = writer(_written())

    reply = writes.write(MODEL, QuestionKind.SITUATIONAL, PASSAGE, "You help {staff}.")

    assert (reply.value, reply.usage.requests) == (ASKED, 1)
    assert "what situation they are in" in seen[0]
    for text in ("You help {staff}.", "leave.pdf", "Leave > Annual", "12 days {of} leave"):
        assert text in seen[0]


def test_a_passage_with_nothing_to_ask_gives_no_question_but_is_counted() -> None:
    writes, _ = writer(_written(usable=False))
    reply = writes.write(MODEL, QuestionKind.DIRECT, PASSAGE, "")
    assert (reply.value, reply.usage.requests) == (None, 1)


@pytest.mark.parametrize(
    ("alone", "supported", "passes"), [(True, True, True), (False, True, False), (True, False, False)]
)
def test_a_question_passes_only_when_both_checks_do(alone: bool, supported: bool, passes: bool) -> None:
    writes, _ = writer({"reason": "r", "stands_alone": alone, "answer_supported": supported})
    assert writes.check(MODEL, QuestionKind.DIRECT, ASKED, ["12 days."]).value is passes


def test_an_out_of_scope_question_is_checked_the_other_way_round() -> None:
    passed = {"reason": "r", "stands_alone": True, "answer_supported": True}
    writes, seen = writer(passed, passed)
    passages: Sequence[str] = ["First.", "Second."]

    writes.check(MODEL, QuestionKind.DIRECT, ASKED, passages)
    writes.check(MODEL, QuestionKind.OUT_OF_SCOPE, ASKED, passages)

    assert "do NOT answer" not in seen[0]
    assert "do NOT answer" in seen[1]
    assert "First." in seen[1]
    assert "Second." in seen[1]


def test_a_busy_provider_is_asked_again_and_a_refusal_is_not() -> None:
    writes, seen = writer(429, 503, _written())
    assert writes.write(MODEL, QuestionKind.DIRECT, PASSAGE, "").value == ASKED
    assert len(seen) == 3

    writes, seen = writer(401)
    with pytest.raises(ScoringCallError) as error:
        writes.write(MODEL, QuestionKind.DIRECT, PASSAGE, "")
    assert (error.value.kind, len(seen)) == (ProviderErrorKind.AUTH, 1)


def test_a_provider_that_stays_busy_fails() -> None:
    writes, seen = writer(429, 429, 429)
    with pytest.raises(ScoringCallError) as error:
        writes.write(MODEL, QuestionKind.DIRECT, PASSAGE, "")
    assert (error.value.kind, len(seen)) == (ProviderErrorKind.RATE_LIMIT, 3)


def test_a_reply_in_another_form_gives_no_question_and_its_calls_are_counted() -> None:
    def chatter(_: list[ModelMessage], __: AgentInfo) -> ModelResponse:
        return ModelResponse([TextPart("Sure, here is a question.")])

    writes, seen = writer(*[chatter] * 5)
    reply = writes.write(MODEL, QuestionKind.DIRECT, PASSAGE, "")
    assert (reply.value, reply.usage.requests) == (None, len(seen))
