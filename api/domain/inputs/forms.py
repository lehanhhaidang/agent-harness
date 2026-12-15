"""What an input request may ask and what an answer must hold (spec P4-01, items 9 and 10). Pure functions.

A form is a flat JSON Schema object in MCP elicitation's subset: `string` (lengths, `format` of `email`, `uri`,
`date`, `date-time`, single choice with `enum` or `oneOf`), `number` and `integer` (bounds), `boolean`, and `array`
of strings for multiple choice. The harness adds `format: "secret"` with a `handler`, which only harness tools may
use: a secret value goes to its handler and is replaced by `PROVIDED` everywhere else.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any
from urllib.parse import urlparse

PROVIDED = "provided"
"""What a secret value reads after its handler took it."""
SECRET = "secret"
MAX_MESSAGE = 1_000
MIN_OPTIONS, MAX_OPTIONS = 2, 10
MAX_OPTION_ID, MAX_OPTION_LABEL = 64, 100
MAX_FIELDS = 10
MAX_TEXT = 200
"""Titles, descriptions, and choice labels in a form."""
MAX_STRING_VALUE = 10_000
FIELD_NAME = re.compile(r"^[A-Za-z0-9_]{1,64}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FORMATS = frozenset({"email", "uri", "date", "date-time"})
COMMON_KEYS = frozenset({"type", "title", "description", "default"})
KEYS_OF = {
    "string": COMMON_KEYS | {"minLength", "maxLength", "format", "enum", "oneOf", "handler"},
    "number": COMMON_KEYS | {"minimum", "maximum"},
    "integer": COMMON_KEYS | {"minimum", "maximum"},
    "boolean": COMMON_KEYS,
    "array": COMMON_KEYS | {"items", "minItems", "maxItems"},
}
CHOSEN = "choice"
"""The content key of a `choose` answer: the chosen option ids."""


class InputProblemError(ValueError):
    """What is wrong, naming the field (or `None` for the request as a whole) and the rule; never the value."""

    def __init__(self, field: str | None, rule: str) -> None:
        super().__init__(f"{field}: {rule}" if field else rule)
        self.field, self.rule = field, rule


# ---------- what may be asked ----------


def check_message(message: str) -> None:
    if not message.strip() or len(message) > MAX_MESSAGE:
        raise InputProblemError("message", f"must be 1 to {MAX_MESSAGE} characters")


def check_options(options: Sequence[tuple[str, str]]) -> None:
    """`(id, label)` pairs of a `choose` request."""
    if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
        raise InputProblemError("options", f"must have {MIN_OPTIONS} to {MAX_OPTIONS} options")
    ids = [option_id for option_id, _ in options]
    if len(set(ids)) != len(ids):
        raise InputProblemError("options", "ids must be unique")
    for option_id, label in options:
        if not 1 <= len(option_id) <= MAX_OPTION_ID or not 1 <= len(label.strip()) <= MAX_OPTION_LABEL:
            raise InputProblemError(
                "options", f"ids take 1 to {MAX_OPTION_ID} characters, labels 1 to {MAX_OPTION_LABEL}"
            )


def check_schema(schema: Mapping[str, Any], *, secrets_allowed: bool) -> None:
    """A form's schema. Raises `InputProblemError`."""
    if schema.get("type") != "object" or not isinstance(schema.get("properties"), Mapping):
        raise InputProblemError("schema", "must be an object with properties")
    if set(schema) - {"type", "properties", "required", "title", "description"}:
        raise InputProblemError("schema", "has keys outside the form subset")
    properties: Mapping[str, Any] = schema["properties"]
    if not 1 <= len(properties) <= MAX_FIELDS:
        raise InputProblemError("schema", f"must have 1 to {MAX_FIELDS} fields")
    required = schema.get("required", [])
    if not isinstance(required, list) or not set(required) <= set(properties):
        raise InputProblemError("schema", "required names fields the form does not have")
    for name, field in properties.items():
        if not FIELD_NAME.match(name):
            raise InputProblemError(name, "field names take 1 to 64 letters, digits, or _")
        if not isinstance(field, Mapping):
            raise InputProblemError(name, "must be an object")
        _check_field(name, field, secrets_allowed=secrets_allowed)


def _check_field(name: str, field: Mapping[str, Any], *, secrets_allowed: bool) -> None:
    kind = field.get("type")
    if kind not in KEYS_OF or set(field) - KEYS_OF[kind]:
        raise InputProblemError(name, "has a type or keys outside the form subset")
    for key in ("title", "description"):
        if key in field and (not isinstance(field[key], str) or len(field[key]) > MAX_TEXT):
            raise InputProblemError(name, f"{key} must be text of at most {MAX_TEXT} characters")
    if kind == "string":
        _check_string(name, field, secrets_allowed=secrets_allowed)
    elif kind == "array":
        _choices_of(name, field.get("items"))


def _check_string(name: str, field: Mapping[str, Any], *, secrets_allowed: bool) -> None:
    fmt = field.get("format")
    if fmt == SECRET:
        if not secrets_allowed:
            raise InputProblemError(name, "secret fields can only be asked by the harness")
        if not isinstance(field.get("handler"), str) or "default" in field or _has_choices(field):
            raise InputProblemError(name, "a secret field names a handler and has no default or choices")
        return
    if "handler" in field:
        raise InputProblemError(name, "only secret fields name a handler")
    if fmt is not None and fmt not in FORMATS:
        raise InputProblemError(name, "has an unknown format")
    if _has_choices(field):
        _choices_of(name, field)


def _has_choices(field: Mapping[str, Any]) -> bool:
    return "enum" in field or "oneOf" in field


def _choices_of(name: str, field: Any) -> list[str]:
    """The values a choice field allows: `enum`, or `oneOf` / `anyOf` of `{const, title}`."""
    if not isinstance(field, Mapping):
        raise InputProblemError(name, "must list its choices")
    if isinstance(field.get("enum"), list):
        values = field["enum"]
    else:
        listed = field.get("oneOf", field.get("anyOf"))
        if not isinstance(listed, list) or not all(isinstance(c, Mapping) for c in listed):
            raise InputProblemError(name, "must list its choices")
        values = [choice.get("const") for choice in listed]
    if not values or not all(isinstance(v, str) and 0 < len(v) <= MAX_TEXT for v in values):
        raise InputProblemError(name, "choices must be non-empty text")
    return values


def secret_handlers(schema: Mapping[str, Any] | None) -> dict[str, str]:
    """`{field: handler}` of a form's secret fields."""
    properties: Mapping[str, Any] = (schema or {}).get("properties", {})
    return {name: f["handler"] for name, f in properties.items() if f.get("format") == SECRET}


def public_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """The schema as the client sees it: handler names are internal."""
    properties = {
        name: {k: v for k, v in field.items() if k != "handler"} for name, field in schema["properties"].items()
    }
    return {**schema, "properties": properties}


# ---------- what an answer must hold ----------


def check_choice(content: Mapping[str, Any] | None, option_ids: Sequence[str], *, multiple: bool) -> dict[str, Any]:
    """`{"choice": [ids]}` with one id, or one or more when `multiple`. Raises `InputProblemError`."""
    chosen = (content or {}).get(CHOSEN)
    if set(content or {}) - {CHOSEN} or not isinstance(chosen, list) or not chosen:
        raise InputProblemError(CHOSEN, "must list the chosen option ids")
    if not multiple and len(chosen) != 1:
        raise InputProblemError(CHOSEN, "must hold exactly one option id")
    if len(set(chosen)) != len(chosen) or not set(chosen) <= set(option_ids):
        raise InputProblemError(CHOSEN, "must hold distinct ids of the offered options")
    return {CHOSEN: list(chosen)}


def check_values(schema: Mapping[str, Any], content: Mapping[str, Any] | None) -> dict[str, Any]:
    """The form's values, checked against its schema. Raises `InputProblemError`."""
    values = dict(content or {})
    properties: Mapping[str, Any] = schema["properties"]
    unknown = sorted(set(values) - set(properties))
    if unknown:
        raise InputProblemError(unknown[0], "is not a field of this form")
    for name in schema.get("required", []):
        if values.get(name) in (None, "", []):
            raise InputProblemError(name, "is required")
    for name, value in values.items():
        if value is not None:
            _check_value(name, properties[name], value)
    return values


def _check_value(name: str, field: Mapping[str, Any], value: Any) -> None:
    kind = field["type"]
    if kind == "string":
        _check_text(name, field, value)
    elif kind in ("number", "integer"):
        _check_number(name, field, value, whole=kind == "integer")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise InputProblemError(name, "must be true or false")
    else:
        _check_many(name, field, value)


def _check_text(name: str, field: Mapping[str, Any], value: Any) -> None:
    if not isinstance(value, str):
        raise InputProblemError(name, "must be text")
    low, high = field.get("minLength", 0), min(field.get("maxLength", MAX_STRING_VALUE), MAX_STRING_VALUE)
    if not low <= len(value) <= high:
        raise InputProblemError(name, f"must be {low} to {high} characters")
    if _has_choices(field) and value not in _choices_of(name, field):
        raise InputProblemError(name, "must be one of the choices")
    fmt = field.get("format")
    if fmt in FORMATS and not _fits_format(fmt, value):
        raise InputProblemError(name, f"must be a valid {fmt}")


def _fits_format(fmt: str, value: str) -> bool:
    try:
        if fmt == "date":
            date.fromisoformat(value)
        elif fmt == "date-time":
            datetime.fromisoformat(value)
    except ValueError:
        return False
    if fmt == "email":
        return bool(EMAIL.match(value))
    if fmt == "uri":
        parsed = urlparse(value)
        return bool(parsed.scheme and parsed.netloc)
    return True


def _check_number(name: str, field: Mapping[str, Any], value: Any, *, whole: bool) -> None:
    allowed = int if whole else int | float
    if isinstance(value, bool) or not isinstance(value, allowed):
        raise InputProblemError(name, "must be a whole number" if whole else "must be a number")
    if "minimum" in field and value < field["minimum"]:
        raise InputProblemError(name, f"must be at least {field['minimum']}")
    if "maximum" in field and value > field["maximum"]:
        raise InputProblemError(name, f"must be at most {field['maximum']}")


def _check_many(name: str, field: Mapping[str, Any], value: Any) -> None:
    allowed = _choices_of(name, field.get("items"))
    if not isinstance(value, list) or len(set(map(str, value))) != len(value) or not set(value) <= set(allowed):
        raise InputProblemError(name, "must hold distinct ones of the choices")
    low, high = field.get("minItems", 0), field.get("maxItems", len(allowed))
    if not low <= len(value) <= high:
        raise InputProblemError(name, f"must hold {low} to {high} choices")


def masked(values: Mapping[str, Any], secret_fields: Sequence[str]) -> dict[str, Any]:
    """The values with every secret one replaced by `PROVIDED`."""
    return {name: PROVIDED if name in secret_fields and value is not None else value for name, value in values.items()}
