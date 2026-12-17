"""Workflow Tool step arguments typed from the tool's JSON schema (spec P4-05, item 6). Pure functions.

The canvas edits every argument as text. A tool that declares a list, an object, a number, or a true/false value
gets that type: `["a", "b"]` becomes a list, `20` a number. Text for a text argument, and values that already have a
type (an argument that is exactly one variable keeps the variable's type), are left as they are.
"""

import json
from collections.abc import Mapping
from typing import Any

NAMES = {
    "array": "a list",
    "object": "an object",
    "integer": "a whole number",
    "number": "a number",
    "boolean": "true or false",
}
"""How a type is named to the admin."""


class ArgumentTypeError(ValueError):
    def __init__(self, name: str, expected: str) -> None:
        super().__init__(f"`{name}` must be {NAMES.get(expected, expected)}.")
        self.name = name
        self.expected = expected


def typed_arguments(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`arguments` with text turned into the types `schema` declares. An empty text for an optional argument is left
    out, so the tool uses its default. Raises `ArgumentTypeError` naming the first argument that cannot be read."""
    found = schema.get("properties")
    properties: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
    required = set(schema.get("required") or [])
    typed: dict[str, Any] = {}
    for name, value in arguments.items():
        if not isinstance(value, str):
            typed[name] = value
            continue
        if not value.strip() and name not in required:
            continue
        typed[name] = _typed(name, value, _types(properties.get(name), schema))
    return typed


def _types(spec: Any, root: Mapping[str, Any]) -> set[str]:
    """The non-null JSON types a property allows; empty when it says nothing (keep the text)."""
    if not isinstance(spec, Mapping):
        return set()
    found: set[str] = set()
    kind = spec.get("type")
    if isinstance(kind, str):
        found.add(kind)
    elif isinstance(kind, list):
        found.update(k for k in kind if isinstance(k, str))
    for key in ("anyOf", "oneOf"):
        for option in spec.get(key) or []:
            found |= _types(option, root)
    if "$ref" in spec and not found:
        found.add("object")
    if "enum" in spec and not found:
        found.add("string")
    return found - {"null"}


def _typed(name: str, text: str, types: set[str]) -> Any:
    if not types or "string" in types:
        return text
    stripped = text.strip()
    if types <= {"integer", "number"}:
        return _number(name, stripped, "integer" if types == {"integer"} else "number")
    if types == {"boolean"}:
        if stripped.lower() in {"true", "false"}:
            return stripped.lower() == "true"
        raise ArgumentTypeError(name, "boolean")
    try:
        parsed = json.loads(stripped)
    except ValueError as error:
        raise ArgumentTypeError(name, min(types)) from error
    if ("array" in types and isinstance(parsed, list)) or ("object" in types and isinstance(parsed, dict)):
        return parsed
    if isinstance(parsed, bool) and "boolean" in types:
        return parsed
    if isinstance(parsed, int | float) and not isinstance(parsed, bool) and types & {"integer", "number"}:
        return parsed
    raise ArgumentTypeError(name, min(types))


def _number(name: str, text: str, kind: str) -> int | float:
    try:
        number = float(text)
    except ValueError as error:
        raise ArgumentTypeError(name, kind) from error
    if kind == "integer":
        if not number.is_integer():
            raise ArgumentTypeError(name, kind)
        return int(number)
    return int(number) if number.is_integer() and "." not in text and "e" not in text.lower() else number
