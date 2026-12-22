"""W4 transformations and W6 structured responses through the versioned runner."""

from dataclasses import replace
from typing import Any
from unittest.mock import Mock
from uuid import uuid4

import pytest

from domain.workflows.nodes import settings_problems
from enums.workflows import NodeType
from libs.caller import WorkspaceId
from services.workflows.run_contracts import (
    AgentState,
    ModelAnswer,
    NodeFailedError,
    NodeWaitingError,
    RunLimits,
    WorkflowRunId,
)
from services.workflows.steps import Step, StepTools, run_step

SOURCE = {"node_key": "start", "port": "out", "path": ["body"]}
MODEL = {"provider": "test", "model": "m"}
SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "number", "minimum": 0, "maximum": 100}},
    "required": ["score"],
    "additionalProperties": False,
}
BATCH = {
    "type": "object",
    "required": ["rows"],
    "properties": {
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "score"],
                "properties": {"id": {"type": "string"}, "score": {"type": "number"}},
            },
        }
    },
}


def tools(limit: int = 100) -> StepTools:
    return StepTools(Mock(), Mock(), Mock(), RunLimits(limit, 30, 1))


def step(kind: str, rows: list[dict], **settings: Any) -> Step:
    if kind not in {"agent", "llm", "merge", "compare_datasets"}:
        settings["source"] = SOURCE
    return Step(
        WorkspaceId(uuid4()), WorkflowRunId(uuid4()), "test", NodeType(kind), settings, {"start": {"body": rows}}
    )


def run(kind: str, rows: list[dict], **settings: Any) -> list[dict]:
    result = run_step(step(kind, rows, **settings), tools())
    return [x["json"] for x in result.outputs["items"]]


def test_edit_reads_original_and_rejects_name_clashes() -> None:
    rows = [{"x": 1, "y": 3}]
    fields = [{"action": "set", "target": "x", "value": 2}, {"action": "copy", "path": ["x"], "target": "y"}]
    assert run("edit_fields", rows, fields=fields) == [{"x": 2, "y": 1}]
    assert rows == [{"x": 1, "y": 3}]
    with pytest.raises(NodeFailedError, match="field_collision"):
        run("edit_fields", rows, fields=[{"action": "rename", "path": ["x"], "target": "y"}])


def test_split_aggregate_and_empty_inputs() -> None:
    settings = {"path": ["list"], "target": "n", "keep": False}
    split = run_step(step("split_out", [{"list": [1, 2]}, {"list": []}], **settings), tools())
    a, b = split.outputs["items"]
    assert a["sources"] == b["sources"]
    assert a["id"] != b["id"]
    assert [a["position"], b["position"]] == [0, 1]
    assert run("aggregate", [a["json"], b["json"]], path=["n"]) == [{"rows": [1, 2]}]
    assert run("aggregate", []) == [{"rows": []}]
    with pytest.raises(NodeFailedError, match="collection_expected"):
        run("split_out", [{"list": None}], **settings)


def test_stable_sort_zero_limit_and_typed_dedupe() -> None:
    rows = [{"id": 1, "n": 80}, {"id": "1", "n": 80}, {"id": 1, "n": 40}]
    assert run("sort", rows, keys=[{"path": ["n"], "kind": "number", "descending": True}]) == rows
    assert run("limit", rows, limit=0, last=True) == []
    assert run("remove_duplicates", rows, keys=[["id"]], last=True) == rows[1:]
    with pytest.raises(NodeFailedError, match="invalid_limit"):
        run("limit", rows, limit=-1)


def test_summary_nulls() -> None:
    rows = [{"key": "a", "n": n} for n in [2, None, 4]] + [{"key": "b", "n": None}]
    metrics = [{"operation": op, "target": op, "path": ["n"]} for op in ["count", "sum", "average"]]
    assert run("summarize", rows, groups=[["key"]], metrics=metrics) == [
        {"key": "a", "count": 3, "sum": 6, "average": 3},
        {"key": "b", "count": 1, "sum": None, "average": None},
    ]


def test_join_checks_multiplicity_before_allocating() -> None:
    ports = {"a": {"items": [{"id": 1}] * 2}, "b": {"items": [{"id": 1}] * 3}}
    pair = replace(step("merge", [], join="left", duplicates="all"), ports=ports)
    with pytest.raises(NodeFailedError, match="item_limit_exceeded"):
        run_step(pair, tools(5))
    output = run_step(pair, tools()).outputs
    assert len(output["items"]) == 6
    assert [s["node_key"] for s in output["items"][0]["sources"]] == ["a", "b"]
    assert run_step(replace(pair, settings={"join": "left", "duplicates": "first"}), tools()).outputs["count"] == 2
    with pytest.raises(NodeFailedError, match="duplicate_key"):
        run_step(replace(pair, settings={"join": "left"}), tools())


def test_compare_preserves_all_ports_even_when_empty() -> None:
    a = {"items": [{"id": 1}, {"id": 2}, {"id": 3, "n": 0}]}
    b = {"items": [{"id": 2}, {"id": 3, "n": False}, {"id": 4}]}
    pair = replace(step("compare_datasets", []), ports={"a": a, "b": b})
    result = run_step(pair, tools())
    assert [result.ports[k]["count"] for k in ("only_a", "same", "different", "only_b")] == [1, 1, 1, 1]
    assert result.ports["different"]["items"][0]["json"]["changes"] == [["n"]]
    empty = run_step(replace(pair, ports={"a": a, "b": {"items": []}}), tools())
    assert [v["count"] for v in empty.ports.values()] == [3, 0, 0, 0]


def test_dst_requires_offset() -> None:
    config = {"path": ["x"], "target": "y", "timezone": "America/New_York", "keep": False}
    with pytest.raises(NodeFailedError, match="ambiguous_time"):
        run("date_time", [{"x": "2025-11-02T01:30:00"}], **config)
    assert run("date_time", [{"x": "2025-11-02T01:30:00-04:00"}], **config) == [{"y": "2025-11-02T05:30:00+00:00"}]


def test_markup_preserves_order_and_rejects_entities() -> None:
    config = {"path": ["x"], "target": "y", "keep": False}
    data = [{"x": "<p>one</p><p>two</p>"}]
    assert run("html", data, selector="p", many=True, **config) == [{"y": ["one", "two"]}]
    assert run("html", data, selector="div", many=True, **config) == [{"y": []}]
    assert "<script>" not in run("markdown", [{"x": "<script>alert(1)</script>"}], **config)[0]["y"]
    tree = run("xml", [{"x": "<x><a>1</a><a>2</a></x>"}], **config)[0]["y"]
    assert [child["text"] for child in tree["children"]] == ["1", "2"]
    assert run("xml", [{"x": tree}], reverse=True, **config) == [{"y": "<x><a>1</a><a>2</a></x>"}]
    with pytest.raises(NodeFailedError, match="invalid_xml"):
        run("xml", [{"x": "<!DOCTYPE r><r/>"}], **config)


@pytest.mark.parametrize(
    ("error", "expected"),
    [("tool_not_found", "sandbox_unavailable"), ("sandbox_timeout", "sandbox_timeout"), (None, "output_type_mismatch")],
)
def test_code_runs_only_in_tool(error: str | None, expected: str) -> None:
    deps = tools()
    tool = Mock()
    tool.call.side_effect = NodeFailedError(error) if error else None
    tool.call.return_value = 'stdout:\n{"score":"7"}'
    with pytest.raises(NodeFailedError, match=expected):
        run_step(step("code", [{"x": True}], code="print(data)", output_schema=SCHEMA), replace(deps, tools=tool))
    assert tool.call.call_args.args[2] == "run_code"


def test_structured_calls_preserve_identity_and_counts() -> None:
    model = Mock()
    model.complete.return_value = ModelAnswer('{"score":75}', 3, 2)
    deps = replace(tools(), models=model)
    rows = [{"id": i} for i in range(3)]
    config = {"source": SOURCE, "mode": "item", "output_schema": SCHEMA}
    request = step("llm", rows, message="Score", model=MODEL, structured=config)
    result = run_step(request, deps)
    assert result.input_tokens == 9
    assert len(result.outputs["items"]) == 3
    assert result.outputs["items"][1]["sources"][0]["index"] == 1
    assert not run_step(replace(request, scope={"start": {"body": []}}), deps).outputs["items"]
    assert model.complete.call_count == 3
    with pytest.raises(NodeFailedError, match="model_capability_missing"):
        run_step(replace(request, settings={"structured": {**config, "strategy": "native"}}), deps)
    assert model.complete.call_count == 3


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ('{"rows":', "invalid_json"),
        ('{"rows":[{"id":"A","score":1},{"id":"B","score":"75"}]}', "schema_mismatch"),
        ('{"rows":[{"id":"A","score":1}]}', "correlation_mismatch"),
        ('{"rows":[{"id":"A","score":1},{"id":"A","score":1}]}', "correlation_mismatch"),
        ('{"rows":[{"id":"B","score":1},{"id":"A","score":3}]}', None),
    ],
)
def test_batch_validation_precedes_release(answer: str, code: str | None) -> None:
    model = Mock()
    model.complete.return_value = ModelAnswer(answer)
    deps = replace(tools(), models=model)
    config = {"output_schema": BATCH, "correlation": "id", "source": SOURCE}
    request = step("llm", [{"id": "A"}, {"id": "B"}], message="Score", model=MODEL, structured=config)
    if code:
        with pytest.raises(NodeFailedError, match=code) as failure:
            run_step(request, deps)
        if code == "schema_mismatch":
            assert "/rows/1/score" in failure.value.message
    else:
        assert run_step(request, deps).outputs["structured"]["rows"][0]["id"] == "B"
    assert model.complete.call_count == 1


def test_schema_rejects_external_reference() -> None:
    config = {"structured": {"output_schema": {"type": "object", "$ref": "https://example.org"}}}
    assert ("structured", "unsupported_schema") in list(settings_problems(NodeType.LLM, config))


def test_agent_resumes_current_item_without_replaying_previous_call() -> None:
    agent = Mock()
    agent.create.side_effect = [uuid4(), uuid4()]
    agent.state.return_value = AgentState(True, '{"score":42}')
    config = {"source": SOURCE, "mode": "item", "output_schema": SCHEMA}
    request = step("agent", [{}, {}], message="Score", mode="use", agent_id=str(uuid4()), structured=config)
    deps = replace(tools(), agents=agent)
    for _ in range(2):
        with pytest.raises(NodeWaitingError) as waiting:
            run_step(request, deps)
        request = replace(request, earlier=waiting.value.outputs)
    assert run_step(request, deps).outputs["structured"] == [{"score": 42}] * 2
    assert agent.create.call_count == 2
