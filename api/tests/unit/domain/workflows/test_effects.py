"""What each step may change outside its run decides whether it may run again without asking (phase W3, section 2)."""

from typing import Any

import pytest

from domain.workflows.nodes import REGISTRY
from enums.workflows import Effect, NodeType


@pytest.mark.parametrize(
    ("kind", "settings", "effect"),
    [
        (NodeType.FILTER, {}, Effect.NONE),
        (NodeType.MERGE, {}, Effect.NONE),
        (NodeType.KNOWLEDGE, {}, Effect.READ),
        (NodeType.LLM, {}, Effect.READ),
        (NodeType.CODE, {}, Effect.READ),
        (NodeType.CONVERT_TO_FILE, {}, Effect.READ),
        (NodeType.HTTP_REQUEST, {}, Effect.READ),
        (NodeType.HTTP_REQUEST, {"method": "POST"}, Effect.WRITE),
        (NodeType.HTTP_REQUEST, {"method": "POST", "read_only": True}, Effect.READ),
        (NodeType.DATA_TABLE, {"operation": "search"}, Effect.READ),
        (NodeType.DATA_TABLE, {"operation": "upsert"}, Effect.WRITE),
        (NodeType.RSS_FEED_READ, {}, Effect.READ),
        (NodeType.RSS_FEED_READ, {"only_new": True}, Effect.WRITE),
        (NodeType.REMOVE_DUPLICATES, {}, Effect.NONE),
        (NodeType.REMOVE_DUPLICATES, {"persistent": True}, Effect.WRITE),
        (NodeType.FOR_EACH, {"step": {"type": "llm", "settings": {}}}, Effect.READ),
        (NodeType.LOOP, {"step": {"type": "tool", "settings": {}}}, Effect.WRITE),
        (NodeType.TOOL, {}, Effect.WRITE),
        (NodeType.AGENT, {}, Effect.WRITE),
        (NodeType.SEND, {}, Effect.WRITE),
        (NodeType.ASK, {}, Effect.WRITE),
        (NodeType.EXECUTE_WORKFLOW, {}, Effect.WRITE),
    ],
)
def test_effect_follows_the_settings(kind: NodeType, settings: dict[str, Any], effect: Effect) -> None:
    assert REGISTRY[kind, 1].effect_of(settings) is effect
