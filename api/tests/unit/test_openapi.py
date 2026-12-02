"""The committed OpenAPI schema drives the generated web client, so it must match the code."""

import json

from scripts.export_openapi import OUTPUT, render_schema


def test_committed_schema_is_up_to_date() -> None:
    assert OUTPUT.read_text(encoding="utf-8") == render_schema(), (
        "api/openapi.json is stale: run `uv run python -m scripts.export_openapi` in api/"
    )


def test_operation_ids_are_unique() -> None:
    schema = json.loads(render_schema())
    ids = [operation["operationId"] for path in schema["paths"].values() for operation in path.values()]

    assert len(ids) == len(set(ids))
