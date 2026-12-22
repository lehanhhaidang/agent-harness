"""How a run moves along edges and fills variables (spec P4-05, items 3, 9, and 11)."""

import pytest

from domain.workflows.graph import parse
from domain.workflows.scheduling import Finished, next_nodes
from domain.workflows.values import VariableMissingError, as_list, evaluate_rule, fill, resolve
from services.workflows.steps import RUNNERS, register_runners


def node(key: str, node_type: str = "template") -> dict:
    return {"version": 1, "key": key, "type": node_type, "title": key, "position": {"x": 0, "y": 0}, "settings": {}}


def edge(source: str, target: str, handle: str = "out") -> dict:
    return {"source": source, "handle": handle, "target": target}


BRANCHES = parse(
    {
        "version": 1,
        "nodes": [node("start", "start"), node("if", "condition"), node("yes"), node("no"), node("join"), node("end")],
        "edges": [
            edge("start", "if"),
            edge("if", "yes", "true"),
            edge("if", "no", "false"),
            edge("yes", "join"),
            edge("no", "join"),
            edge("join", "end"),
        ],
    },
    10,
)


def test_the_branch_not_taken_is_skipped_and_the_join_runs_once() -> None:
    first = next_nodes(BRANCHES, {}, frozenset())
    assert (first.ready, first.skipped) == (("start",), ())

    after_if = {"start": Finished("out"), "if": Finished("true")}
    step = next_nodes(BRANCHES, after_if, frozenset())
    assert (step.ready, step.skipped) == (("yes",), ("no",))

    done = {**after_if, "yes": Finished("out"), "no": Finished(None)}
    assert next_nodes(BRANCHES, done, frozenset()).ready == ("join",)


def test_a_node_waits_for_every_incoming_edge_to_be_decided() -> None:
    finished = {"start": Finished("out"), "if": Finished("true")}
    assert "join" not in next_nodes(BRANCHES, finished, frozenset({"yes"})).ready


def test_everything_behind_a_skipped_branch_alone_is_skipped() -> None:
    graph = parse(
        {
            "version": 1,
            "nodes": [node("start", "start"), node("if", "condition"), node("a"), node("b"), node("end")],
            "edges": [edge("start", "if"), edge("if", "a", "true"), edge("a", "b"), edge("if", "end", "false")],
        },
        10,
    )
    step = next_nodes(graph, {"start": Finished("out"), "if": Finished("false")}, frozenset())
    assert (step.ready, step.skipped) == (("end",), ("a", "b"))


def test_variables_are_filled_from_upstream_outputs() -> None:
    scope = {"start": {"inputs": {"topic": "AI"}}, "llm": {"json": {"links": ["x", "y"]}}}
    assert fill("Topic: {{start.inputs.topic}}, {{ llm.json.links.1 }}", scope) == "Topic: AI, y"
    assert fill("{{llm.json}}", scope) == '{"links": ["x", "y"]}'
    assert resolve("{{llm.json.links}}", scope) == ["x", "y"]
    with pytest.raises(VariableMissingError):
        fill("{{start.inputs.nothing}}", scope)


def test_a_for_each_list_reads_json_or_lines() -> None:
    assert as_list(["a"]) == ["a"]
    assert as_list('["a", "b"]') == ["a", "b"]
    assert as_list("a\n\n b \n") == ["a", "b"]


@pytest.mark.parametrize(
    ("operator", "left", "right", "expected"),
    [
        ("equals", " yes ", "yes", True),
        ("contains", "breaking news", "news", True),
        ("greater_than", "10", "9", True),
        ("less_than", "abc", "abd", True),
        ("is_empty", "[]", "", True),
        ("is_not_empty", "x", "", True),
    ],
)
def test_condition_rules(operator: str, left: str, right: str, expected: bool) -> None:
    assert evaluate_rule(operator, left, right) is expected


def test_registration_rejects_duplicate_execution_handlers() -> None:
    with pytest.raises(ValueError, match="Duplicate workflow runner"):
        register_runners(RUNNERS, RUNNERS)
