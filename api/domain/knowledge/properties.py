"""Document properties and the conditions that filter by them (spec P1-later-05, section 4).

A knowledge base declares fields (`status: text`); each document may hold a value per field. A condition
compares one field. Conditions are joined with "and". A document without a value matches only `empty`, or
any condition with `or_empty`; in particular it does not match `is_not`.

Everything here raises `InvalidPropertyError`, whose message is safe to show to the admin and the model.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from unicodedata import normalize

from enums.knowledge import PropertyOperator, PropertyType

MAX_FIELDS = 20
MAX_TEXT_CHARS = 200
MAX_CONDITIONS = 20
MAX_LISTED_VALUES = 50
"""Values of one `in` condition."""
TODAY = "today"
"""A date condition's value that means the day of the search."""

_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

_NO_VALUE = frozenset({PropertyOperator.EMPTY, PropertyOperator.NOT_EMPTY})
_SAME = frozenset({PropertyOperator.IS, PropertyOperator.IS_NOT})
_ORDER = frozenset({PropertyOperator.LT, PropertyOperator.LTE, PropertyOperator.GT, PropertyOperator.GTE})
OPERATORS: Mapping[PropertyType, frozenset[PropertyOperator]] = {
    PropertyType.TEXT: _NO_VALUE | _SAME | {PropertyOperator.IN},
    PropertyType.NUMBER: _NO_VALUE | _SAME | _ORDER,
    PropertyType.DATE: _NO_VALUE | _SAME | _ORDER,
}

type PropertyValue = str | float


class InvalidPropertyError(ValueError):
    """`message` names the field and what is wrong with it."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class PropertyField:
    name: str
    type: PropertyType


@dataclass(frozen=True, slots=True)
class PropertyCondition:
    field: str
    operator: PropertyOperator
    value: PropertyValue | tuple[str, ...] | None = None
    """A tuple only for `in`; None only for `empty` and `not_empty`; `today` on a date field is resolved when
    searching."""
    or_empty: bool = False
    """Also accept documents without a value."""

    @property
    def accepts_no_value(self) -> bool:
        return self.or_empty or self.operator is PropertyOperator.EMPTY


def check_fields(fields: Sequence[PropertyField]) -> tuple[PropertyField, ...]:
    if len(fields) > MAX_FIELDS:
        raise InvalidPropertyError(f"A knowledge base can have at most {MAX_FIELDS} fields.")
    seen: set[str] = set()
    for field in fields:
        if not _NAME.fullmatch(field.name):
            raise InvalidPropertyError(
                f'"{field.name}" is not a valid field name: use up to 40 lower-case letters, digits, and underscores,'
                " starting with a letter."
            )
        if field.name in seen:
            raise InvalidPropertyError(f'The field "{field.name}" is listed twice.')
        seen.add(field.name)
    return tuple(fields)


def check_changes(
    fields: Sequence[PropertyField], changes: Mapping[str, PropertyValue | None]
) -> dict[str, PropertyValue | None]:
    """New values for a document, normalized. None, or a blank text, removes the value."""
    by_name = {f.name: f for f in fields}
    checked: dict[str, PropertyValue | None] = {}
    for name, value in changes.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            _known(by_name, name)
            checked[name] = None
        else:
            checked[name] = _value(_known(by_name, name), value)
    return checked


def check_conditions(
    fields: Sequence[PropertyField], conditions: Sequence[PropertyCondition]
) -> tuple[PropertyCondition, ...]:
    if len(conditions) > MAX_CONDITIONS:
        raise InvalidPropertyError(f"Use at most {MAX_CONDITIONS} conditions.")
    by_name = {f.name: f for f in fields}
    return tuple(_condition(_known(by_name, c.field), c) for c in conditions)


def resolve_today(
    fields: Sequence[PropertyField], conditions: Sequence[PropertyCondition], today: date
) -> tuple[PropertyCondition, ...]:
    """`today` in conditions on date fields replaced by the date; a text field may really hold the word."""
    dates = {f.name for f in fields if f.type is PropertyType.DATE}
    return tuple(
        replace(c, value=today.isoformat()) if c.field in dates and c.value == TODAY else c for c in conditions
    )


def _known(by_name: Mapping[str, PropertyField], name: str) -> PropertyField:
    field = by_name.get(name)
    if field is None:
        raise InvalidPropertyError(f'There is no field "{name}". {describe_fields(list(by_name.values()))}')
    return field


def describe_fields(fields: Sequence[PropertyField]) -> str:
    if not fields:
        return "There are no fields to filter by."
    return "Fields: " + ", ".join(f"{f.name} ({f.type.value})" for f in fields) + "."


def _condition(field: PropertyField, condition: PropertyCondition) -> PropertyCondition:
    operator = condition.operator
    allowed = OPERATORS[field.type]
    if operator not in allowed:
        names = ", ".join(o.value for o in PropertyOperator if o in allowed)
        raise InvalidPropertyError(f'"{field.name}" is a {field.type.value} field; use one of: {names}.')
    if operator in _NO_VALUE:
        # "not empty, or empty" would accept every document, so `or_empty` is dropped here.
        return PropertyCondition(field.name, operator)
    value = condition.value
    if operator is PropertyOperator.IN:
        listed = value if isinstance(value, tuple) else ()
        if not 1 <= len(listed) <= MAX_LISTED_VALUES:
            raise InvalidPropertyError(f'"{field.name}" needs a list of 1 to {MAX_LISTED_VALUES} values.')
        return replace(condition, value=tuple(dict.fromkeys(_text(field, v) for v in listed)))
    if value is None or isinstance(value, tuple):
        raise InvalidPropertyError(f'"{field.name}" needs one value.')
    if field.type is PropertyType.DATE and isinstance(value, str) and value.strip().lower() == TODAY:
        return replace(condition, value=TODAY)
    return replace(condition, value=_value(field, value))


def _value(field: PropertyField, value: PropertyValue) -> PropertyValue:
    if field.type is PropertyType.NUMBER:
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            raise InvalidPropertyError(f'"{field.name}" needs a number.')
        return value
    if field.type is PropertyType.TEXT:
        return _text(field, value)
    text = value.strip() if isinstance(value, str) else ""
    if not _DATE.fullmatch(text):
        raise InvalidPropertyError(f'"{field.name}" needs a date written as YYYY-MM-DD.')
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as error:
        raise InvalidPropertyError(f'"{field.name}": {text} is not a date.') from error


def _text(field: PropertyField, value: object) -> str:
    text = " ".join(normalize("NFC", value).split()) if isinstance(value, str) else ""
    if not text or len(text) > MAX_TEXT_CHARS or "\x00" in text:
        raise InvalidPropertyError(f'"{field.name}" needs a text of 1 to {MAX_TEXT_CHARS} characters.')
    return text
