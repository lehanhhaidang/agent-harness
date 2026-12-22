"""What a stored graph keeps besides nodes and edges: disabled steps, containers, sizes and notes."""

from typing import Any

import pytest

from domain.workflows.graph import GraphShapeError, dump, parse


def graph(**extra: Any) -> dict[str, Any]:
    node = {"version": 1, "key": "a", "type": "template", "title": "", "position": {"x": 0, "y": 0}, "settings": {}}
    return {"version": 1, "nodes": [{**node, **extra}], "edges": []}


def test_the_new_fields_survive_a_save() -> None:
    raw = graph(disabled=True, parent="each", size={"width": 640, "height": 260})
    raw["notes"] = [{"text": "Hi", "x": 1, "y": 2, "color": "yellow", "width": 200, "height": 90}]
    assert dump(parse(raw, 5)) == raw


def test_defaults_are_left_out() -> None:
    raw = graph()
    assert dump(parse(graph(disabled=False, parent=None, size=None), 5)) == raw


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ({"disabled": "yes"}, "invalid_node"),
        ({"parent": 3}, "invalid_node"),
        ({"size": {"width": 0, "height": 10}}, "invalid_size"),
        ({"size": {"width": 10}}, "invalid_size"),
    ],
)
def test_wrong_fields_are_refused(extra: dict[str, Any], reason: str) -> None:
    with pytest.raises(GraphShapeError) as error:
        parse(graph(**extra), 5)
    assert error.value.reason == reason


@pytest.mark.parametrize("extra", [{"color": "red;x"}, {"width": -1}, {"height": "tall"}])
def test_wrong_notes_are_refused(extra: dict[str, Any]) -> None:
    raw = graph()
    raw["notes"] = [{"text": "Hi", "x": 0, "y": 0, **extra}]
    with pytest.raises(GraphShapeError):
        parse(raw, 5)
