"""A workflow started by a chat message: the Start step's `chat` settings and what the message gives (spec W10-10)."""

import re
from collections.abc import Iterable, Mapping
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from domain.workflows.graph import Graph, Problem
from enums.workflows import NodeType, OnBusy

MAX_HISTORY = 50
MAX_QUEUE = 100
MAX_FAILED_TEXT = 2000
_COMMAND = re.compile(r"/([A-Za-z0-9_]+)(?:@\w+)?(?:\s+(.*))?", re.DOTALL)
NO_SENDER: Mapping[str, Any] = {"id": None, "name": None, "username": None, "verified": False}
NO_MESSAGE: Mapping[str, Any] = {
    "text": None,
    "command": None,
    "args": "",
    "button": None,
    "channel": None,
    "chat_kind": None,
    "conversation_id": None,
    "message_id": None,
    "sender": NO_SENDER,
    "history": [],
}
"""`start.message` of a run that no chat message started; what a channel does not know keeps these values."""


class ChatTrigger(BaseModel, extra="forbid", frozen=True):
    history: int = Field(default=0, ge=0, le=MAX_HISTORY, strict=True)
    """How many earlier messages of the conversation the run gets."""
    on_busy: OnBusy = OnBusy.QUEUE
    queue_limit: int = Field(default=5, ge=1, le=MAX_QUEUE, strict=True)
    """Messages of one conversation that may wait behind the one being worked on."""
    failed_text: str = Field(default="", max_length=MAX_FAILED_TEXT, strict=True)
    """What the person reads when the run fails; empty is a fixed sentence."""


def chat_trigger(graph: Graph) -> ChatTrigger | None:
    """The settings of a published graph; None when chat messages do not start it."""
    settings = next((node.settings for node in graph.nodes if node.type is NodeType.START), {})
    return None if settings.get("chat") is None else ChatTrigger.model_validate(settings["chat"])


def is_chat_trigger(raw: Any) -> bool:
    try:
        ChatTrigger.model_validate(raw)
    except ValidationError:
        return False
    return True


def split_command(text: str) -> tuple[str | None, str]:
    """`/price@my_bot 5` is the command `price` with `5`; other text is no command."""
    found = _COMMAND.fullmatch(text.strip())
    return (found[1].lower(), (found[2] or "").strip()) if found else (None, "")


def message_of(text: str, **known: Any) -> dict[str, Any]:
    """`start.message` for `text`, with what the channel knows."""
    command, args = split_command(text)
    return {**NO_MESSAGE, "text": text, "command": command, "args": args, **known}


def chat_problems(graph: Graph) -> Iterable[Problem]:
    """What would leave the person without an answer, or the run without its inputs."""
    start = next((node for node in graph.nodes if node.type is NodeType.START), None)
    if start is None or start.settings.get("chat") is None:
        return
    steps = [node for node in graph.nodes if not node.disabled]
    answers = any(
        node.type is NodeType.REPLY or (node.type is NodeType.END and node.settings.get("outputs")) for node in steps
    )
    if not answers:
        yield Problem("chat_never_answers", start.key, "chat")
    inputs = start.settings.get("inputs")
    if isinstance(inputs, Mapping) and inputs.get("required"):
        yield Problem("chat_has_no_fields", start.key, "inputs")
