"""The light state of a run, and steps turned off."""

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from enums.workflows import NodeRunStatus, WorkflowRunStatus
from services.workflows.run_contracts import NodeResult, RunNotFoundError
from tests.unit.services.workflows.support import Bench, bench, chain, node


def caller(b: Bench) -> Any:
    return cast(Any, SimpleNamespace(workspace_id=b.workspace_id, account_id=uuid4()))


def test_a_disabled_step_passes_its_input_on_without_running() -> None:
    b = bench()
    post = {**node("post", "http_request", url="https://x.test/orders", method="POST"), "disabled": True}
    end = node("end", "end", outputs=[{"name": "said", "value": "{{post.text}}"}])
    run = b.queued(*chain(node("start", "start"), node("say", "template", text="Hi"), post, end))

    b.service.advance(run)

    assert b.http.calls == []
    summary, _ = b.service.state(caller(b), run)
    assert summary.status is WorkflowRunStatus.SUCCEEDED
    assert b.nodes(run)["end"].outputs == {"said": "Hi"}


def test_the_state_counts_items_without_giving_data() -> None:
    b = bench()
    run = b.queued(
        *chain(node("start", "start"), node("get", "http_request", url="https://x.test"), node("end", "end"))
    )
    b.service.advance(run)

    _, nodes = b.service.state(caller(b), run)

    assert {n.key: (n.status, dict(n.items)) for n in nodes} == {
        "start": (NodeRunStatus.SUCCEEDED, {"out": 1}),
        "get": (NodeRunStatus.SUCCEEDED, {"out": 1}),
        "end": (NodeRunStatus.SUCCEEDED, {"out": 1}),
    }
    assert b.service.node(caller(b), run, "get").outputs["items"][0]["json"]["status"] == 200


def test_items_are_counted_per_port() -> None:
    result = NodeResult({}, "true", ports={"true": {"items": [1, 2]}, "false": {"items": []}})
    assert result.item_counts() == {"true": 2, "false": 0}


def test_another_workspace_sees_neither_the_run_nor_its_nodes() -> None:
    b, other = bench(), bench()
    run = b.queued(*chain(node("start", "start"), node("end", "end")))
    b.service.advance(run)
    for read in (lambda: b.service.state(caller(other), run), lambda: b.service.node(caller(other), run, "start")):
        with pytest.raises(RunNotFoundError):
            read()
    with pytest.raises(RunNotFoundError):
        b.service.node(caller(b), run, "missing")
