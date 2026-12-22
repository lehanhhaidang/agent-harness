"""Workflow item provenance, typed keys and bounded output construction."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from domain.workflows.collections import MISSING, Binding, CollectionContext, CollectionError, Path, read_path

type Row = dict[str, Any]
type Rows = list[Row]


def value(row: Row, path: Path, index: int) -> Any:
    result = read_path(row["json"], path)
    if result is MISSING:
        raise CollectionError("missing_path", f"Item {index + 1}: {path}")
    return result


def token(value: Any) -> str:
    """Distinct strings, numbers, null and booleans. JSON numbers 1 and 1.0 compare equal."""
    if type(value) is float and value.is_integer():
        value = int(value)
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def check_count(context: CollectionContext, count: int) -> None:
    if count > context.item_limit:
        raise CollectionError("item_limit_exceeded", f"Expected at most {context.item_limit} items.")


def _linked(raw: Any, index: int) -> Row:
    if not (
        isinstance(raw, dict)
        and isinstance(raw.get("id"), str)
        and isinstance(raw.get("json"), dict)
        and isinstance(raw.get("sources"), list)
    ):
        raise CollectionError("item_type_mismatch", f"Item {index + 1}: expected a linked object.")
    return raw


def inputs(raw: Any, binding: Binding, context: CollectionContext, linked: bool) -> Rows:
    if not isinstance(raw, list):
        raise CollectionError("collection_expected", f"{binding.node_key}: {binding.path} expected array.")
    check_count(context, len(raw))
    context.check(raw)
    if linked:
        return [_linked(row, i) for i, row in enumerate(raw)]
    rows = []
    for i, data in enumerate(raw):
        if not isinstance(data, dict):
            raise CollectionError("item_type_mismatch", f"Item {i + 1}: expected object.")
        identity = token([context.run, binding.node_key, binding.port, binding.path, i])
        source = {"run": context.run, **binding.model_dump(), "index": i, "item_id": identity}
        rows.append({"id": identity, "json": data, "sources": [source]})
    return rows


@dataclass
class Output:
    context: CollectionContext
    key: str
    rows: Rows = field(default_factory=list)
    size: int = 0

    def append(self, row: Row) -> None:
        check_count(self.context, len(self.rows) + 1)
        self.size += len(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
        if self.size > self.context.byte_limit:
            raise CollectionError("payload_limit_exceeded", "Collection exceeds the payload limit.")
        self.rows.append(row)

    def emit(self, data: Row, parents: Iterable[Row], position: int | None = None) -> Row:
        identity = token([self.context.run, self.key, len(self.rows)])
        row: Row = {"id": identity, "json": data, "sources": [src for parent in parents for src in parent["sources"]]}
        if position is not None:
            row["position"] = position
        self.append(row)
        return row
