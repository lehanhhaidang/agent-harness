"""The Start step's `sse` settings (spec W11-07)."""

import json
from typing import Any
from uuid import uuid4

import pytest

from domain.workflows.events import event_body, is_event_trigger
from domain.workflows.graph import triggers_of
from domain.workflows.nodes import settings_problems
from enums.workflows import NodeType, RunTrigger


@pytest.mark.parametrize(
    ("sse", "fits"),
    [
        ({"url": "https://a.vn/events"}, True),
        ({"url": "https://a.vn/events", "credential_id": str(uuid4())}, True),
        ({"url": "https://a.vn/events", "credential_id": None}, True),
        ({"url": ""}, False),
        ({"url": "ftp://a.vn"}, False),
        ({"url": "https://me:secret@a.vn/events"}, False),
        ({"url": "https://a.vn", "credential_id": "x"}, False),
        ({"url": "https://a.vn", "more": 1}, False),
        ({}, False),
        (True, False),
    ],
)
def test_settings(sse: Any, fits: bool) -> None:
    assert is_event_trigger(sse) is fits
    assert list(settings_problems(NodeType.START, {"sse": sse})) == ([] if fits else ["sse"])


def test_it_is_a_trigger() -> None:
    start = {"type": "start", "settings": {"sse": {"url": "https://a.vn"}}}
    assert triggers_of({"nodes": [start]}) == (RunTrigger.SSE,)


def test_the_body_of_an_event() -> None:
    assert event_body('{"a": 1}') == {"a": 1}
    assert event_body("[1, 2]") == {"value": [1, 2]}
    with pytest.raises(json.JSONDecodeError):
        event_body("ping")
