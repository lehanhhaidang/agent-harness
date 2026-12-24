"""The cases the canvas checks too (`web/src/features/workflows/checks.test.ts`): both sides must agree."""

import json
import operator
from pathlib import Path
from typing import Any

import pytest

from controllers.console.workflows import _service
from domain.workflows.checks import publish_problems
from domain.workflows.graph import parse
from domain.workflows.nodes import REGISTRY

CASES = json.loads((Path(__file__).parents[3] / "fixtures" / "workflow_checks.json").read_text(encoding="utf-8"))
MAX_NODES = 50


def key(problem: dict[str, Any]) -> tuple[str, str, str]:
    return (problem["code"], problem["node"] or "", problem["setting"] or "")


@pytest.mark.parametrize("case", CASES["cases"], ids=operator.itemgetter("name"))
def test_the_api_finds_the_shared_problems(case: dict[str, Any]) -> None:
    found = publish_problems(parse(case["graph"], MAX_NODES))
    got = sorted((p.code, p.node or "", p.setting or "") for p in found)
    assert got == sorted(key(p) for p in case["problems"])


def test_editor_fixture_tracks_registered_outputs() -> None:
    assert CASES["outputs"] == {d.kind.value: sorted(d.outputs) for d in REGISTRY.values()}
    assert CASES["can_fail"] == {d.kind.value: d.can_retry for d in REGISTRY.values() if d.can_fail and not d.container}
    services = {d.kind.value: _service(d.service).model_dump(mode="json") for d in REGISTRY.values() if d.service}
    assert CASES["services"] == services
    assert CASES["containers"] == {d.kind.value: d.version for d in REGISTRY.values() if d.container}
