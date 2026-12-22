"""Closed subset of JSON Schema for workflow results. Never resolve references or coerce model output."""

import json
import math
from collections.abc import Iterable, Mapping
from typing import Any, Never, Self

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import Field, ValidationError, model_validator

from domain.workflows.collections import Binding, CollectionError, Rule, StrictRecord

type Schema = dict[str, Any]
TYPES = frozenset({"object", "array", "number", "integer", "string", "boolean", "null"})
COMMON = frozenset({"type", "description", "enum"})
KEYWORDS = {
    "object": {"properties", "required", "additionalProperties"},
    "array": {"items"},
    "number": {"minimum", "maximum"},
    "integer": {"minimum", "maximum"},
}


def pointer(path: Iterable[Any]) -> str:
    return "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in path)


def _unsupported(path: list[str]) -> Never:
    raise CollectionError("unsupported_schema", pointer(path))


def _kind(schema: Schema, path: list[str]) -> str:
    kind = schema.get("type")
    if isinstance(kind, list):
        if len(kind) != 2 or "null" not in kind or len(set(kind)) != 2:
            _unsupported([*path, "type"])
        kind = next(k for k in kind if k != "null")
    if not isinstance(kind, str) or kind not in TYPES:
        _unsupported([*path, "type"])
    return kind


def _visit(schema: Any, path: list[str]) -> None:
    if not isinstance(schema, dict):
        _unsupported(path)
    kind = _kind(schema, path)
    for keyword in schema:
        if keyword not in COMMON and keyword not in KEYWORDS.get(kind, set()):
            _unsupported([*path, keyword])
    if kind == "array":
        _visit(schema.get("items"), [*path, "items"])
    if kind == "object":
        properties = schema.get("properties", {})
        if not isinstance(schema.get("additionalProperties", True), bool):
            _unsupported([*path, "additionalProperties"])
        if set(schema.get("required", [])) - properties.keys():
            _unsupported([*path, "required"])
        for key, child in properties.items():
            _visit(child, [*path, "properties", key])


def check_schema(schema: Schema) -> None:
    """Accept object roots only. Reject unknown keywords even if the validator would ignore them."""
    if schema.get("type") != "object":
        _unsupported(["type"])
    try:
        Draft202012Validator.check_schema(schema)
        _visit(schema, [])
        json.dumps(schema, allow_nan=False)
    except SchemaError as error:
        raise CollectionError("unsupported_schema", pointer(error.path)) from error
    except CollectionError:
        raise
    except (TypeError, ValueError, RecursionError) as error:
        raise CollectionError("unsupported_schema", "/") from error


class ModelChoice(StrictRecord):
    rule: Rule
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)


class OutputSettings(StrictRecord):
    choices: list[ModelChoice] = []
    fallback: bool = True
    output_schema: Schema
    source: Binding | None = None
    mode: str = Field(default="batch", pattern="^(batch|item)$")
    strategy: str = Field(default="prompt", pattern="^(prompt|native)$")
    correlation: str | None = Field(default=None, min_length=1)
    rows: str = Field(default="rows", min_length=1)

    @model_validator(mode="after")
    def validate_contract(self) -> Self:
        check_schema(self.output_schema)
        if self.mode == "item" and not self.source:
            raise ValueError("source")
        if self.choices and self.mode != "item":
            raise ValueError("choices")
        if self.correlation:
            rows = self.output_schema.get("properties", {}).get(self.rows, {})
            if (
                not self.source
                or self.mode != "batch"
                or self.correlation not in rows.get("items", {}).get("properties", {})
            ):
                raise ValueError("correlation")
        return self


def structured_problems(settings: Mapping[str, Any]) -> Iterable[tuple[str, str]]:
    if "structured" in settings:
        try:
            config = OutputSettings.model_validate(settings["structured"])
            if config.choices and settings.get("mode") == "use":
                yield ("structured", "model_not_selected")
        except ValidationError:
            yield ("structured", "unsupported_schema")


def _type(value: Any) -> str:
    return {
        str: "string",
        int: "integer",
        float: "number",
        dict: "object",
        list: "array",
        bool: "boolean",
        type(None): "null",
    }.get(type(value), "unknown")


def _finite(raw: str) -> float:
    number = float(raw)
    if not math.isfinite(number):
        raise ValueError("invalid_number")
    return number


def checked_json(raw: str, schema: Schema) -> dict[str, Any]:
    """Validate the complete answer, including nested fields. Diagnostics contain no response values."""
    try:
        data = json.loads(raw, parse_constant=_finite, parse_float=_finite)
    except (ValueError, RecursionError) as error:
        raise CollectionError("invalid_json", "Expected a complete JSON document.") from error
    error = next(Draft202012Validator(schema).iter_errors(data), None)
    if error:
        path = list(error.path)
        actual = _type(error.instance)
        if error.validator == "required":
            path.append(next(k for k in error.validator_value if k not in error.instance))
            actual = "missing"
        expected = error.validator_value if error.validator == "type" else error.validator
        raise CollectionError("schema_mismatch", f"{pointer(path)}: expected {expected}, received {actual}")
    return data


def index_keys(rows: Any, key: str) -> dict[tuple[str, Any], int]:
    """Index in arrival order, retaining the distinction between 1 and "1"."""
    found = {}
    if not isinstance(rows, list):
        raise CollectionError("correlation_mismatch", "Missing rows.")
    for index, row in enumerate(rows):
        value = row.get(key) if isinstance(row, dict) else None
        if type(value) not in {str, int} or value == "":
            raise CollectionError("correlation_mismatch", f"Item {index + 1}: missing or invalid {key}.")
        token = (_type(value), value)
        if token in found:
            raise CollectionError("correlation_mismatch", f"Item {index + 1}: duplicate {key}.")
        found[token] = index
    return found


def correlate(config: OutputSettings, inputs: list[dict[str, Any]], result: dict[str, Any]) -> list[list[int]]:
    """Return slices of the flattened source list in model response order."""
    key = config.correlation
    if not key:
        return []
    expected = index_keys([row["json"] for row in inputs], key)
    actual = index_keys(result.get(config.rows), key)
    if expected.keys() != actual.keys():
        unknown = [index + 1 for token, index in actual.items() if token not in expected]
        missing = [index + 1 for token, index in expected.items() if token not in actual]
        raise CollectionError(
            "correlation_mismatch", f"{key}: unknown output rows {unknown[:5]}, missing input rows {missing[:5]}."
        )
    offsets = [0]
    for row in inputs:
        offsets.append(offsets[-1] + len(row["sources"]))
    return [offsets[expected[token] : expected[token] + 2] for token in actual]
