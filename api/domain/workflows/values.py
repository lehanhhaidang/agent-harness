"""Filling variables in, reading lists, and testing conditions during a run (spec P4-05, items 3 and 9).
Pure functions."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from domain.workflows.variables import REFERENCE, Reference

type Scope = Mapping[str, Any]
"""Each finished node's outputs by node key, plus `item` and `index` inside a For-each step."""


class VariableMissingError(LookupError):
    def __init__(self, reference: str) -> None:
        super().__init__(reference)
        self.reference = reference


def lookup(scope: Scope, ref: Reference) -> Any:
    """The value `ref` names. Raises `VariableMissingError` when the node or a field is missing."""
    if ref.node not in scope:
        raise VariableMissingError(_name(ref))
    value = scope[ref.node]
    for part in ref.path:
        value = _field(value, part)
        if value is _MISSING:
            raise VariableMissingError(_name(ref))
    return value


_MISSING = object()


def _field(value: Any, part: str) -> Any:
    if isinstance(value, str):
        value = _json_or(value, value)
    if isinstance(value, Mapping):
        return value.get(part, _MISSING)
    if isinstance(value, list) and part.isdigit() and int(part) < len(value):
        return value[int(part)]
    return _MISSING


def _name(ref: Reference) -> str:
    return ".".join((ref.node, *ref.path))


def as_text(value: Any) -> str:
    """How a value reads inside text: strings as they are, everything else as JSON."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False)


def fill(text: str, scope: Scope) -> str:
    """`text` with every `{{node.field}}` replaced. Raises `VariableMissingError`."""

    def replace(match: Any) -> str:
        path = tuple(part for part in match.group(2).split(".") if part)
        return as_text(lookup(scope, Reference(match.group(1), path)))

    return REFERENCE.sub(replace, text)


def fill_all(value: Any, scope: Scope) -> Any:
    """Every string inside `value` filled, keeping its lists and objects."""
    if isinstance(value, str):
        return fill(value, scope)
    if isinstance(value, Mapping):
        return {key: fill_all(item, scope) for key, item in value.items()}
    if isinstance(value, list):
        return [fill_all(item, scope) for item in value]
    return value


def resolve(text: str, scope: Scope) -> Any:
    """The value of a setting that is exactly one reference, keeping its type; other text is filled in."""
    match = REFERENCE.fullmatch(text.strip())
    if match is None:
        return fill(text, scope)
    path = tuple(part for part in match.group(2).split(".") if part)
    return lookup(scope, Reference(match.group(1), path))


def fill_typed(value: Any, scope: Scope) -> Any:
    """As `fill_all`, but a string that is exactly one reference becomes the value itself: a list stays a list."""
    if isinstance(value, str):
        return resolve(value, scope)
    if isinstance(value, Mapping):
        return {key: fill_typed(item, scope) for key, item in value.items()}
    if isinstance(value, list):
        return [fill_typed(item, scope) for item in value]
    return value


def as_list(value: Any) -> list[Any]:
    """A For-each list: a JSON list as it is, a JSON text holding a list, or else the non-empty lines of a text."""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        parsed = _json_or(value, None)
        if isinstance(parsed, list):
            return parsed
        return [line.strip() for line in value.splitlines() if line.strip()]
    if value is None:
        return []
    return [value]


def _json_or(text: str, default: Any) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return default


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def evaluate_rule(operator: str, left: str, right: str) -> bool:
    """One rule of a Condition, on the filled-in texts. Numbers compare as numbers when both sides are numbers."""
    tests = {
        "equals": lambda: left.strip() == right.strip(),
        "not_equals": lambda: left.strip() != right.strip(),
        "contains": lambda: right in left,
        "not_contains": lambda: right not in left,
        "is_empty": lambda: not left.strip() or left.strip() in {"[]", "{}", "null"},
        "is_not_empty": lambda: bool(left.strip()) and left.strip() not in {"[]", "{}", "null"},
        "greater_than": lambda: _compare(left, right) > 0,
        "less_than": lambda: _compare(left, right) < 0,
    }
    return tests[operator]()


def _compare(left: str, right: str) -> int:
    a, b = _number(left), _number(right)
    if a is None or b is None:
        return (left > right) - (left < right)
    return (a > b) - (a < b)


def all_or_any(match: str, results: Sequence[bool]) -> bool:
    return all(results) if match == "all" else any(results)
