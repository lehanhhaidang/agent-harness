"""Checks before a workflow is published (spec P4-05, items 2, 3, and 10)."""

from typing import Any

import pytest

from domain.workflows.checks import publish_problems
from domain.workflows.graph import GraphShapeError, Problem, parse

MAX_NODES = 50
MODEL = {"provider": "openai", "model": "gpt-test"}


def node(key: str, node_type: str, **settings: Any) -> dict[str, Any]:
    return {
        "version": 1,
        "key": key,
        "type": node_type,
        "title": key,
        "position": {"x": 0, "y": 0},
        "settings": settings,
    }


def edge(source: str, target: str, handle: str = "out") -> dict[str, str]:
    return {"source": source, "handle": handle, "target": target}


def problems(nodes: list[dict], edges: list[dict]) -> list[Problem]:
    return publish_problems(parse({"version": 1, "nodes": nodes, "edges": edges}, MAX_NODES))


def news() -> tuple[list[dict], list[dict]]:
    topic = {"type": "object", "properties": {"topic": {"type": "string", "title": "Topic"}}}
    nodes = [
        node("start", "start", inputs=topic),
        node("fetch", "tool", tool="fetch_page", arguments={"url": "https://news.example/{{start.inputs.topic}}"}),
        node("links", "llm", model=MODEL, message="Links in: {{fetch.text}}", json=True),
        node(
            "each",
            "for_each",
            list="{{links.json}}",
            step={"type": "agent", "settings": {"mode": "use", "agent_id": "a", "message": "{{item}}"}},
        ),
        node("post", "template", text="{{each.results}}"),
        node("check", "ask", kind="approval", message="Post this? {{post.text}}"),
        node("end", "end", outputs=[{"name": "post", "value": "{{post.text}}"}]),
    ]
    edges = [
        edge("start", "fetch"),
        edge("fetch", "links"),
        edge("links", "each"),
        edge("each", "post"),
        edge("post", "check"),
        edge("check", "end", "approved"),
    ]
    return nodes, edges


def test_the_news_workflow_may_be_published() -> None:
    assert problems(*news()) == []


def test_a_graph_needs_one_start_an_end_and_reachable_nodes_without_cycles() -> None:
    nodes = [node("a", "template", text="x"), node("b", "template", text="y")]
    found = problems(nodes, [edge("a", "b"), edge("b", "a")])
    assert {p.code for p in found} >= {"one_start_needed", "end_needed", "cycle"}

    nodes = [node("start", "start"), node("end", "end"), node("lost", "template", text="x")]
    assert problems(nodes, [edge("start", "end")]) == [Problem("unreachable", "lost")]


def test_edges_must_use_the_source_handles() -> None:
    nodes = [
        node("start", "start"),
        node("if", "condition", rules=[{"left": "{{start.trigger}}", "operator": "equals", "right": "manual"}]),
        node("end", "end"),
    ]
    found = problems(nodes, [edge("start", "if"), edge("if", "end", "maybe"), edge("if", "end", "true")])
    assert found == [Problem("unknown_handle", "if", "maybe")]


def test_the_error_branch_is_a_handle_only_when_turned_on() -> None:
    llm = node("ask", "llm", model=MODEL, message="hi")
    nodes = [node("start", "start"), llm, node("end", "end")]
    edges = [edge("start", "ask"), edge("ask", "end"), edge("ask", "end", "error")]
    assert problems(nodes, edges) == [Problem("unknown_handle", "ask", "error")]
    llm["settings"]["on_error"] = "branch"
    assert problems(nodes, edges) == []


def test_variables_must_name_an_upstream_field() -> None:
    nodes = [
        node("start", "start"),
        node("a", "template", text="{{b.text}} {{start.nothing}} {{ghost.text}} {{start.inputs.topic}}"),
        node("b", "template", text="ok"),
        node("end", "end"),
    ]
    found = problems(nodes, [edge("start", "a"), edge("a", "b"), edge("b", "end")])
    assert [p.code for p in found] == ["variable_not_upstream", "unknown_field", "unknown_variable", "unknown_field"]


def test_item_is_only_known_inside_a_for_each_step() -> None:
    nodes = [node("start", "start"), node("a", "template", text="{{item}}"), node("end", "end")]
    assert problems(nodes, [edge("start", "a"), edge("a", "end")]) == [Problem("unknown_variable", "a", "text")]


@pytest.mark.parametrize(
    ("kind", "settings", "setting"),
    [
        ("llm", {"message": "hi"}, "model"),
        ("agent", {"mode": "use", "message": "hi"}, "agent_id"),
        ("agent", {"mode": "define", "message": "hi", "model": MODEL}, "instructions"),
        ("knowledge", {"knowledge_base_ids": ["k"], "query": "q", "top_k": 99}, "top_k"),
        ("knowledge", {"knowledge_base_ids": ["k"], "query": "q", "method": "magic"}, "method"),
        ("knowledge", {"knowledge_base_ids": ["k"], "query": "q", "fusion_mode": "sum"}, "fusion_mode"),
        ("knowledge", {"knowledge_base_ids": ["k"], "query": "q", "vector_weight": 1.5}, "vector_weight"),
        ("knowledge", {"knowledge_base_ids": ["k"], "query": "q", "score_threshold": -0.1}, "score_threshold"),
        ("knowledge", {"knowledge_base_ids": ["k"], "query": "q", "rerank_enabled": True}, "rerank_provider"),
        ("for_each", {"list": "not a variable", "step": {"type": "llm", "settings": {}}}, "list"),
        ("ask", {"kind": "choose", "message": "Pick", "options": [{"id": "a", "label": "A"}]}, "options"),
        ("end", {"outputs": [{"name": "x", "value": "1"}, {"name": "x", "value": "2"}]}, "outputs"),
        ("tool", {"tool": "t", "retry": 9}, "retry"),
    ],
)
def test_settings_are_checked_per_node_type(kind: str, settings: dict, setting: str) -> None:
    nodes = [node("start", "start"), node("n", kind, **settings), node("end", "end")]
    found = problems(nodes, [edge("start", "n"), edge("n", "end")] if kind != "end" else [edge("start", "n")])
    assert setting in {p.setting for p in found if p.node == "n"}


@pytest.mark.parametrize(
    "raw",
    [
        [],
        {"version": 1, "nodes": "x"},
        {"version": 1, "nodes": [node("start", "start"), node("start", "end")]},
        {"version": 1, "nodes": [node("1bad", "start")]},
        {"version": 1, "nodes": [node("a", "robot")]},
        {"version": 1, "nodes": [node("a", "start")], "edges": [{"source": "a"}]},
        {"version": 1, "nodes": [node(f"n{i}", "template") for i in range(MAX_NODES + 1)]},
    ],
)
def test_a_draft_that_is_not_a_graph_is_refused(raw: Any) -> None:
    with pytest.raises(GraphShapeError):
        parse(raw, MAX_NODES)
