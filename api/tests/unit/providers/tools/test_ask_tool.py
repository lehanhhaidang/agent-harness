"""`ask_user` turns the model's arguments into a question and returns the answer (spec P4-01, items 1, 3, 4, 9)."""

import json
from typing import Any

import pytest

from enums.approvals import InputAction, InputAsker, InputKind
from enums.tools import ToolErrorCode
from providers.tool.ask import AskToolPlugin
from services.chat.contracts import InputAnswer, InputAsk, InputOption, ToolCall, ToolOutcome
from services.tools.contracts import ToolInvocation
from tests.fakes.tools import context

PLUGIN = AskToolPlugin()


def invocation(arguments: dict[str, Any], answer: InputAnswer | None = None) -> ToolInvocation:
    return ToolInvocation("ask_user", ToolCall("c1", arguments, answer=answer), {}, {}, context())


def test_a_choice_becomes_a_question_from_the_model() -> None:
    options = [{"id": "sales", "label": "Sales"}, {"id": "hr", "label": "HR"}]

    asked = PLUGIN.asks(invocation({"kind": "choose", "message": "Which team?", "options": options}))

    assert asked == InputAsk(
        InputKind.CHOOSE,
        "Which team?",
        InputAsker.MODEL,
        options=(InputOption("sales", "Sales"), InputOption("hr", "HR")),
    )


def test_a_form_becomes_a_schema() -> None:
    fields = {"email": {"type": "string", "format": "email"}, "seats": {"type": "integer", "minimum": 1}}

    asked = PLUGIN.asks(invocation({"kind": "form", "message": "Details?", "fields": fields, "required": ["email"]}))

    assert isinstance(asked, InputAsk)
    assert asked.schema == {"type": "object", "properties": fields, "required": ["email"]}


@pytest.mark.parametrize(
    "arguments",
    [
        {"kind": "choose", "message": "One?", "options": [{"id": "a", "label": "A"}]},
        {"kind": "form", "message": "Key?", "fields": {"k": {"type": "string", "format": "secret", "handler": "x"}}},
        {"kind": "confirm", "message": " "},
        {"kind": "approval", "message": "Go?"},
    ],
)
def test_a_question_that_cannot_be_asked_fails_the_call(arguments: dict[str, Any]) -> None:
    refused = PLUGIN.asks(invocation(arguments))

    assert isinstance(refused, ToolOutcome)
    assert refused.error_code == ToolErrorCode.INVALID_INPUT_REQUEST


def test_once_answered_it_asks_nothing_and_returns_the_answer() -> None:
    answer = InputAnswer(InputAction.ACCEPT, {"choice": ["hr"]})
    arguments = {"kind": "confirm", "message": "Send it?"}

    assert PLUGIN.asks(invocation(arguments, answer)) is None
    outcome = PLUGIN.invoke(invocation(arguments, answer))
    assert json.loads(outcome.text) == {"action": "accept", "content": {"choice": ["hr"]}}
    timed_out = PLUGIN.invoke(invocation(arguments, InputAnswer(InputAction.CANCEL, timed_out=True)))
    assert json.loads(timed_out.text) == {"action": "cancel", "reason": "timeout"}


def test_outside_a_chat_there_is_nobody_to_answer() -> None:
    outcome = PLUGIN.invoke(invocation({"kind": "confirm", "message": "Send it?"}))

    assert outcome.error_code == ToolErrorCode.INVALID_INPUT_REQUEST
