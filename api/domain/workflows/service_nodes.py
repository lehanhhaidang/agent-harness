"""Steps for one outside service each, declared as data (spec W11-01).

A service has operations and an operation has fields. The publish checks, the catalog the editor draws its form from,
and the values a run gives to an operation all read the same declaration.
"""

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from domain.inputs.forms import InputProblemError, check_schema
from domain.workflows.collections import Binding
from domain.workflows.values import Scope, as_text, fill, fill_typed, resolve
from enums.workflows import Effect

type Settings = Mapping[str, Any]
COMMON = frozenset({"operation", "credential_id", "source", "retry", "on_error"})
VARIABLE = "{{"


class FieldKind(StrEnum):
    TEXT = "text"
    LONG = "long"
    NUMBER = "number"
    FLAG = "flag"
    CHOICE = "choice"
    LIST = "list"
    """Typed with commas or as JSON, or one variable that holds a list."""
    JSON = "json"
    DATE = "date"
    FILES = "files"
    """One variable that holds a file or the items of a step that makes files."""
    FORM = "form"
    """The fields of a form, as a JSON Schema object, or one variable that holds one."""
    ROWS = "rows"
    """A list of small forms, or one variable that holds a list of objects."""


class CredentialUse(StrEnum):
    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"


@dataclass(frozen=True, slots=True)
class ServiceField:
    name: str
    kind: FieldKind = FieldKind.TEXT
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] = ()
    low: float | None = None
    high: float | None = None
    shown: Mapping[str, tuple[Any, ...]] = field(default_factory=dict)
    """Counts only while every named field has one of these values."""
    lookup: str | None = None
    """The list of the service that offers values."""
    lookup_by: tuple[str, ...] = ()
    """The settings this list depends on, such as the database whose properties it offers."""
    advanced: bool = False
    """Shown under Options."""
    columns: "tuple[ServiceField, ...]" = ()
    """The form of one row."""


@dataclass(frozen=True, slots=True)
class ServiceOperation:
    name: str
    fields: tuple[ServiceField, ...] = ()
    effect: Effect = Effect.READ
    rows_when: Mapping[str, tuple[Any, ...]] | None = None
    """Works on the rows of `source` while the named fields have these values, so it needs one."""
    asks: bool = False
    """Sends a question and waits for its answer. Once, without a `source`."""


@dataclass(frozen=True, slots=True)
class Service:
    operations: tuple[ServiceOperation, ...]
    credential: CredentialUse = CredentialUse.NONE
    hosts: tuple[str, ...] = ()
    """Where the credential is sent, so what it must allow."""

    def operation(self, settings: Settings) -> ServiceOperation | None:
        return next((op for op in self.operations if op.name == settings.get("operation")), None)

    def effect(self, settings: Settings) -> Effect:
        """The strongest effect while no operation is chosen."""
        chosen = self.operation(settings)
        if chosen is not None:
            return chosen.effect
        return Effect.WRITE if any(op.effect is Effect.WRITE for op in self.operations) else Effect.READ

    def check(self, settings: Settings) -> Iterable[str | tuple[str, str]]:
        operation = self.operation(settings)
        if operation is None:
            yield "operation"
            return
        yield from self._check_common(operation, settings)
        used = {f.name: f for f in fields_of(operation, settings)}
        for name in settings:
            if name not in COMMON and name not in {f.name for f in operation.fields}:
                yield name
        for name, given in used.items():
            value = settings.get(name)
            if _empty(value):
                if given.required and given.default is None:
                    yield (name, "setting_required")
            elif not _fits(given, value):
                yield name

    def _check_common(self, operation: ServiceOperation, settings: Settings) -> Iterable[str | tuple[str, str]]:
        credential = settings.get("credential_id")
        if _empty(credential):
            # An empty text is a credential still to be chosen; null is a step without one.
            if self.credential is CredentialUse.REQUIRED or credential == "":
                yield ("credential_id", "setting_required")
        elif self.credential is CredentialUse.NONE or not _is_id(credential):
            yield "credential_id"
        source = settings.get("source")
        if source is None:
            if operation.rows_when is not None and _matches(operation.rows_when, operation.fields, settings):
                yield ("source", "setting_required")
        elif operation.asks or not _is_binding(source):
            yield "source"


def fields_of(operation: ServiceOperation, settings: Settings) -> list[ServiceField]:
    """The fields that count with these settings."""
    return _shown(operation.fields, settings)


def _shown(fields: Sequence[ServiceField], settings: Settings) -> list[ServiceField]:
    return [f for f in fields if _matches(f.shown, fields, settings)]


def _matches(wanted: Mapping[str, tuple[Any, ...]], fields: Sequence[ServiceField], settings: Settings) -> bool:
    defaults = {f.name: f.default for f in fields}
    return all((defaults.get(n) if _empty(settings.get(n)) else settings[n]) in values for n, values in wanted.items())


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str | list | Mapping) and not value)


def _is_id(value: Any) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return True


def _is_binding(value: Any) -> bool:
    try:
        return bool(Binding.model_validate(value).node_key)
    except ValidationError:
        return False


def _fits(given: ServiceField, value: Any) -> bool:
    if isinstance(value, str) and VARIABLE in value:
        return True
    if given.kind is FieldKind.CHOICE:
        return value in given.choices
    if given.kind is FieldKind.ROWS:
        return isinstance(value, list) and all(_row_fits(given.columns, row) for row in value)
    if given.kind not in _CONVERTERS:
        return isinstance(value, str) or (given.kind is FieldKind.LIST and isinstance(value, list))
    try:
        _convert(given, value)
    except InvalidValueError:
        return False
    return True


def _row_fits(columns: Sequence[ServiceField], row: Any) -> bool:
    if not isinstance(row, Mapping) or row.keys() - {c.name for c in columns}:
        return False
    return all(
        not (c.required and c.default is None) if _empty(row.get(c.name)) else _fits(c, row[c.name])
        for c in _shown(columns, row)
    )


# ---------- the values of a run ----------


class InvalidValueError(ValueError):
    def __init__(self, name: str) -> None:
        super().__init__(f"The value of {name} does not fit.")


def values_for(fields: Sequence[ServiceField], settings: Settings, scope: Scope) -> dict[str, Any]:
    """Each field with its variables filled in, as the type it has. Empty fields without a default are left out.
    Raises `InvalidValueError` or `VariableMissingError`."""
    values = {}
    for given in fields:
        raw = settings.get(given.name)
        if given.kind is FieldKind.ROWS:
            value = _rows(given, raw, scope)
        else:
            value = None if _empty(raw) else _convert(given, _filled(given.kind, raw, scope))
        if _empty(value):
            value = given.default
        if value is not None:
            values[given.name] = value
        elif given.required:
            raise InvalidValueError(given.name)
    return values


def _rows(given: ServiceField, raw: Any, scope: Scope) -> list[dict[str, Any]] | None:
    if _empty(raw):
        return None
    if isinstance(raw, str):  # one variable: its values are data, not text to fill in
        raw, scope = resolve(raw, scope), {}
    if not isinstance(raw, list) or not all(isinstance(row, Mapping) for row in raw):
        raise InvalidValueError(given.name)
    return [values_for(_shown(given.columns, row), row, scope) for row in raw]


def _filled(kind: FieldKind, raw: Any, scope: Scope) -> Any:
    if not isinstance(raw, str):
        return fill_typed(raw, scope)
    if kind in {FieldKind.TEXT, FieldKind.LONG, FieldKind.CHOICE, FieldKind.DATE}:
        return fill(raw, scope)
    return resolve(raw, scope)


def _convert(given: ServiceField, value: Any) -> Any:
    if convert := _CONVERTERS.get(given.kind):
        return convert(given, value)
    if given.kind is FieldKind.LIST:
        return _list(value)
    if given.kind is FieldKind.CHOICE and value not in given.choices:
        raise InvalidValueError(given.name)
    return as_text(value)


def _number(given: ServiceField, value: Any) -> int | float:
    try:
        number = float(value) if not isinstance(value, bool) else float("nan")
    except (TypeError, ValueError) as error:
        raise InvalidValueError(given.name) from error
    low, high = given.low, given.high
    if number != number or abs(number) == float("inf"):
        raise InvalidValueError(given.name)
    if (low is not None and number < low) or (high is not None and number > high):
        raise InvalidValueError(given.name)
    return int(number) if number.is_integer() else number


def _flag(given: ServiceField, value: Any) -> bool:
    known = {"true": True, "false": False}
    found = value if isinstance(value, bool) else known.get(str(value).strip().lower())
    if found is None:
        raise InvalidValueError(given.name)
    return found


def _list(value: Any) -> list[Any]:
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if not isinstance(parsed, list):
            return [part.strip() for part in value.split(",") if part.strip()]
        return parsed
    return value if isinstance(value, list) else [value]


def _form(given: ServiceField, value: Any) -> dict[str, Any]:
    schema = _json(given, value)
    try:
        check_schema(schema if isinstance(schema, dict) else {}, secrets_allowed=False)
    except InputProblemError as error:
        raise InvalidValueError(given.name) from error
    return schema


def _files(given: ServiceField, value: Any) -> list[dict[str, Any]]:
    entries = value if isinstance(value, list) else [value]
    if not all(isinstance(entry, dict) for entry in entries):
        raise InvalidValueError(given.name)
    return [entry.get("json", entry) for entry in entries]


def _json(given: ServiceField, value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except ValueError as error:
        raise InvalidValueError(given.name) from error


_CONVERTERS: Mapping[FieldKind, Callable[[ServiceField, Any], Any]] = {
    FieldKind.NUMBER: _number,
    FieldKind.FLAG: _flag,
    FieldKind.JSON: _json,
    FieldKind.FORM: _form,
    FieldKind.FILES: _files,
}
