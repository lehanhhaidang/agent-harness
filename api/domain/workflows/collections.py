"""Typed paths and collection transforms. User JSON never supplies item provenance."""

import json
import math
import operator
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

OPERATORS = {
    "number": ["eq", "ne", "gt", "ge", "lt", "le"],
    "string": ["eq", "ne", "contains"],
    "boolean": ["eq", "ne"],
    "presence": ["missing", "null"],
}
COMPARE: dict[str, Callable[[Any, Any], bool]] = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": operator.gt,
    "ge": operator.ge,
    "lt": operator.lt,
    "le": operator.le,
    "contains": operator.contains,
}
MISSING = object()
type Path = list[str | int]


class CollectionError(ValueError):
    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        super().__init__(detail)


def read_path(value: Any, path: Path) -> Any:
    """A numeric index never selects an object key, and a string never indexes an array."""
    for key in path:
        if isinstance(key, str) and isinstance(value, Mapping):
            value = value.get(key, MISSING)
        elif type(key) is int and isinstance(value, list) and 0 <= key < len(value):
            value = value[key]
        else:
            return MISSING
    return value


class StrictRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Binding(StrictRecord):
    node_key: str
    port: str = Field(min_length=1)
    path: Path = Field(min_length=1)

    def resolve(self, scope: Mapping[str, Any]) -> Any:
        value = read_path(scope.get(self.node_key), self.path)
        if value is MISSING:
            raise CollectionError("missing_path", f"{self.node_key}: {self.path}")
        return value


def matches_type(value: Any, kind: str) -> bool:
    if kind == "number":
        return type(value) is int or type(value) is float and math.isfinite(value)
    return type(value) is {"boolean": bool, "string": str}.get(kind)


class Rule(StrictRecord):
    path: Path = Field(min_length=1)
    kind: str
    operator: str
    value: str | bool | int | float | None = None

    @model_validator(mode="after")
    def check(self) -> "Rule":
        if self.operator not in OPERATORS.get(self.kind, []):
            raise ValueError("invalid_operator")
        if self.kind == "presence":
            if self.value is not None:
                raise ValueError("unexpected_value")
        elif not matches_type(self.value, self.kind):
            raise ValueError("invalid_operand")
        return self

    def evaluate(self, row: dict[str, Any], index: int) -> bool:
        actual = read_path(row, self.path)
        if self.kind == "presence":
            return actual is (None if self.operator == "null" else MISSING)
        if actual is MISSING:
            raise CollectionError("missing_path", f"Item {index + 1}: {self.path}")
        if not matches_type(actual, self.kind):
            raise CollectionError("item_type_mismatch", f"Item {index + 1}: {self.path} expected {self.kind}")
        return COMPARE[self.operator](actual, self.value)


class FilterSettings(StrictRecord):
    source: Binding
    match: Literal["all", "any"]
    rules: list[Rule] = Field(min_length=1)


@dataclass(frozen=True)
class CollectionContext:
    run: str
    item_limit: int
    byte_limit: int

    def check(self, value: Any) -> None:
        if len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()) > self.byte_limit:
            raise CollectionError("payload_limit_exceeded", "Collection exceeds the payload limit.")


def filter_rows(
    settings: FilterSettings, scope: Mapping[str, Any], context: CollectionContext, linked: bool = False
) -> dict[str, Any]:
    """Only a registered collection output can pass through existing item identities."""
    source = settings.source
    rows = source.resolve(scope)
    if not isinstance(rows, list):
        raise CollectionError("collection_expected", "Select an array of objects.")
    if len(rows) > context.item_limit:
        raise CollectionError("item_limit_exceeded", "Too many items.")
    context.check(rows)
    kept = []
    combine = all if settings.match == "all" else any
    for index, raw in enumerate(rows):
        if linked and (
            not isinstance(raw, dict)
            or not isinstance(raw.get("id"), str)
            or not isinstance(raw.get("sources"), list)
            or "json" not in raw
        ):
            raise CollectionError("item_type_mismatch", f"Item {index + 1}: expected linked item")
        row = raw["json"] if linked else raw
        if not isinstance(row, dict):
            raise CollectionError("item_type_mismatch", f"Item {index + 1}: expected object")
        results = [rule.evaluate(row, index) for rule in settings.rules]
        if combine(results):
            identity = json.dumps(
                [context.run, source.node_key, source.port, source.path, index], separators=(",", ":")
            )
            kept.append(
                raw
                if linked
                else {
                    "id": identity,
                    "json": row,
                    "sources": [
                        {
                            "run": context.run,
                            "node_key": source.node_key,
                            "port": source.port,
                            "path": source.path,
                            "index": index,
                            "item_id": identity,
                        }
                    ],
                }
            )
    output = {"items": kept, "received": len(rows), "kept": len(kept), "removed": len(rows) - len(kept)}
    context.check(output)
    return output
