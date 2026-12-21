"""The worker must validate model replies before releasing linked rows downstream."""

from fastapi.testclient import TestClient

from tests.integration.controllers.test_workflow_runs import MODEL, by_key, edge, node, run, setup, workflow

SCORE = {
    "type": "object",
    "properties": {"score": {"type": "integer", "minimum": 0, "maximum": 100}},
    "required": ["score"],
    "additionalProperties": False,
}


def test_structured_call_counts_and_validated_results(client: TestClient) -> None:
    csrf, runner = setup(client, ['{"score":40}', '{"score":91}', '{"score":"75"}'])
    source = {"node_key": "start", "port": "out", "path": ["body", "rows"]}
    nodes = [
        node("start", "start"),
        node(
            "assess",
            "llm",
            model=MODEL,
            message="Score",
            structured={"source": source, "mode": "item", "output_schema": SCORE},
        ),
        node(
            "accept",
            "filter",
            source={"node_key": "assess", "port": "out", "path": ["items"]},
            match="all",
            rules=[{"path": ["structured", "score"], "kind": "number", "operator": "ge", "value": 75}],
        ),
        node("end", "end"),
    ]
    edges = [edge("start", "assess"), edge("assess", "accept"), edge("accept", "end")]
    key = workflow(client, csrf, nodes, edges)
    empty = by_key(run(client, csrf, key, body={"rows": []}))
    assert empty["assess"]["outputs"]["structured"] == []
    assert not runner.requests
    steps = by_key(run(client, csrf, key, body={"rows": [{"id": "A"}, {"id": "B"}]}))
    assert steps["assess"]["outputs"]["structured"] == [{"score": 40}, {"score": 91}]
    assert steps["assess"]["input_tokens"] == 14
    assert steps["assess"]["output_tokens"] == 4
    assert len(runner.requests) == 2
    (row,) = steps["accept"]["outputs"]["items"]
    assert row["json"]["structured"] == {"score": 91}
    assert row["sources"][0]["index"] == 1
    invalid = by_key(run(client, csrf, key, body={"rows": [{"id": "C"}]}))
    assert invalid["assess"]["error_code"] == "schema_mismatch"
    assert "/score" in invalid["assess"]["error_message"]
    assert "accept" not in invalid
    assert len(runner.requests) == 3
