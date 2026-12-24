"""A workflow started by a chat message: its settings and what the message gives (spec W10-10)."""

from typing import Any

import pytest

from domain.workflows.chat import NO_MESSAGE, ChatTrigger, chat_trigger, split_command
from domain.workflows.checks import publish_problems
from domain.workflows.graph import parse
from domain.workflows.nodes import settings_problems
from enums.workflows import NodeType, OnBusy
from tests.unit.services.workflows.support import node
from tests.unit.services.workflows.test_containers import edge


@pytest.mark.parametrize(
    ("text", "command", "args"),
    [
        ("/btc", "btc", ""),
        ("/BTC  5 days ", "btc", "5 days"),
        ("/price@my_bot 5", "price", "5"),
        ("/alert\nBTC\n60000", "alert", "BTC\n60000"),
        ("price /btc", None, ""),
        ("/", None, ""),
        ("//comment", None, ""),
        ("/@bot", None, ""),
    ],
)
def test_a_command_is_split_from_its_arguments(text: str, command: str | None, args: str) -> None:
    assert split_command(text) == (command, args)


def test_a_run_without_a_message_has_every_field_empty() -> None:
    assert set(NO_MESSAGE) == {
        "text", "command", "args", "button", "channel", "chat_kind", "conversation_id", "message_id", "sender",
        "history",
    }  # fmt: skip
    assert NO_MESSAGE["sender"] == {"id": None, "name": None, "username": None, "verified": False}
    assert (NO_MESSAGE["text"], NO_MESSAGE["history"]) == (None, [])


def graph(start: dict[str, Any], *steps: dict[str, Any]) -> Any:
    nodes = [node("start", "start", **start), *steps]
    edges = [edge(a["key"], z["key"]) for a, z in zip(nodes, nodes[1:], strict=False)]
    return parse({"version": 1, "nodes": nodes, "edges": edges}, 50)


def test_the_trigger_and_its_suggested_values() -> None:
    assert chat_trigger(graph({})) is None
    assert chat_trigger(graph({"chat": {}})) == ChatTrigger(
        history=0, on_busy=OnBusy.QUEUE, queue_limit=5, failed_text=""
    )
    assert chat_trigger(graph({"chat": {"on_busy": "skip", "history": 4}})) == ChatTrigger(
        history=4, on_busy=OnBusy.SKIP
    )


@pytest.mark.parametrize(
    "chat",
    [{"history": -1}, {"history": 51}, {"on_busy": "drop"}, {"queue_limit": 0}, {"failed_text": 3}, {"x": 1}, "yes"],
)
def test_wrong_trigger_settings_are_found(chat: Any) -> None:
    assert "chat" in settings_problems(NodeType.START, {"chat": chat})


def found(start: dict[str, Any], *steps: dict[str, Any]) -> list[tuple[str, str | None]]:
    return [(p.code, p.node) for p in publish_problems(graph(start, *steps))]


def test_a_chat_that_never_gets_an_answer_is_reported() -> None:
    outputs = [{"name": "price", "value": "{{start.message.text}}"}]
    silent, answering = node("end", "end", outputs=[]), node("end", "end", outputs=outputs)
    reply = node("reply", "reply", message="Hi {{start.message.sender.name}}")

    assert found({"chat": {}}, silent) == [("chat_never_answers", "start")]
    assert found({"chat": {}}, answering) == []
    assert found({"chat": {}}, reply, silent) == []
    assert found({"chat": {}}, reply | {"disabled": True}, silent) == [("chat_never_answers", "start")]
    assert found({}, silent) == []


def test_a_chat_cannot_fill_in_required_fields() -> None:
    inputs = {"type": "object", "properties": {"coin": {"type": "string"}}, "required": ["coin"]}
    answering = node("end", "end", outputs=[{"name": "a", "value": "b"}])
    assert found({"chat": {}, "inputs": inputs}, answering) == [("chat_has_no_fields", "start")]


@pytest.mark.parametrize(
    ("settings", "problems"),
    [
        ({}, ["message"]),
        ({"message": "Hi", "buttons": [[{"text": "Open", "url": "https://a.example"}]]}, []),
        ({"message": "Hi", "buttons": [[{"text": "Open"}]]}, ["buttons"]),
        ({"message": "Hi", "file": "{{x.items}}", "file_as": "video"}, ["file_as"]),
        ({"message": "Hi", "format": "html"}, ["format"]),
        ({"message": "Hi", "wait": True, "wait_minutes": 60, "buttons": [[{"text": "Yes", "value": "y"}]]}, []),
        ({"message": "Hi", "buttons": [[{"text": "Yes", "value": "y", "url": "https://a.example"}]]}, ["buttons"]),
        ({"message": "Hi", "wait": "yes", "wait_minutes": 0}, ["wait", "wait_minutes"]),
        ({"message": "Hi", "wait": True, "wait_minutes": 43201}, ["wait_minutes"]),
    ],
)
def test_reply_settings(settings: dict[str, Any], problems: list[str]) -> None:
    codes = [p if isinstance(p, str) else p[0] for p in settings_problems(NodeType.REPLY, settings)]
    assert codes == problems
