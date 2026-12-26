"""Validation and masking of credential values against a plugin's schema. Pure functions."""

from collections.abc import Mapping
from urllib.parse import urlsplit

from enums.providers import FieldType
from services.providers.contracts import (
    CredentialValues,
    FormField,
    InvalidCredentialsInputError,
    SecretNeededForNewAddressError,
)

MASK_VISIBLE_PREFIX = 4
MASK_VISIBLE_SUFFIX = 2
MASK_MIN_LENGTH = 10
MASK_FILL = "*" * 12
DEFAULT_PORTS = {"http": 80, "https": 443}


def mask_secret(value: str) -> str:
    """Show only the ends of a secret; short secrets are fully hidden."""
    if len(value) < MASK_MIN_LENGTH:
        return MASK_FILL
    return f"{value[:MASK_VISIBLE_PREFIX]}{MASK_FILL}{value[-MASK_VISIBLE_SUFFIX:]}"


def mask_values(schema: tuple[FormField, ...], values: CredentialValues) -> dict[str, str]:
    secrets = {f.name for f in schema if f.type is FieldType.SECRET}
    return {name: mask_secret(value) if name in secrets else value for name, value in values.items()}


def merge_and_validate(
    schema: tuple[FormField, ...], submitted: Mapping[str, str], existing: CredentialValues | None
) -> dict[str, str]:
    """Return the values to store.

    A secret submitted exactly as its masked form keeps the existing value, so the
    Admin UI can echo masked values back without the server ever sending secrets.
    Unknown fields are dropped. Raises `InvalidCredentialsInputError` naming the bad fields.

    Invariant: a kept secret goes only to the address it was entered for. Raises
    `SecretNeededForNewAddressError` when an address field changed and a secret came back masked.
    """
    result: dict[str, str] = {}
    problems: list[str] = []
    for spec in schema:
        value = _resolve(spec, submitted.get(spec.name, "").strip(), existing)
        if value:
            result[spec.name] = value
        problem = _problem(spec, value)
        if problem:
            problems.append(problem)
    if problems:
        raise InvalidCredentialsInputError("; ".join(problems))
    if existing is not None and _moved(schema, result, existing) and _keeps_a_secret(schema, submitted, existing):
        raise SecretNeededForNewAddressError
    return result


def same_address(one: str, other: str) -> bool:
    """Whether both name the same place. The case of the host, a stated default port, and a last slash do not
    count; everything else does, since customers of one host may differ only by path."""
    return _address(one) == _address(other)


def _address(text: str) -> tuple[object, ...]:
    clean = text.strip()
    try:
        parts = urlsplit(clean)
        port = parts.port or DEFAULT_PORTS.get(parts.scheme)
    except ValueError:
        return (clean,)
    if not parts.hostname:
        return (clean.lower(),)
    return (parts.scheme, parts.username, parts.password, parts.hostname, port, parts.path.rstrip("/"), parts.query)


def _moved(schema: tuple[FormField, ...], values: CredentialValues, existing: CredentialValues) -> bool:
    return any(
        not same_address(values.get(spec.name, ""), existing.get(spec.name, spec.default or ""))
        for spec in schema
        if spec.is_address
    )


def _keeps_a_secret(schema: tuple[FormField, ...], submitted: Mapping[str, str], existing: CredentialValues) -> bool:
    return any(
        bool(existing.get(spec.name)) and submitted.get(spec.name, "").strip() == mask_secret(existing[spec.name])
        for spec in schema
        if spec.type is FieldType.SECRET
    )


def _resolve(spec: FormField, value: str, existing: CredentialValues | None) -> str:
    previous = (existing or {}).get(spec.name, "")
    if spec.type is FieldType.SECRET and previous and value == mask_secret(previous):
        return previous
    return value or (spec.default or "")


def _problem(spec: FormField, value: str) -> str | None:
    if not value:
        return f"{spec.label} is required" if spec.required else None
    if spec.type is FieldType.SELECT and value not in spec.options:
        return f"{spec.label} must be one of: {', '.join(spec.options)}"
    if spec.type is FieldType.NUMBER:
        return _number_problem(spec, value)
    if spec.type is FieldType.BOOLEAN and value not in {"true", "false"}:
        return f"{spec.label} must be true or false"
    return None


def _number_problem(spec: FormField, value: str) -> str | None:
    if not _is_number(value):
        return f"{spec.label} must be a number"
    if spec.minimum is not None and not float(value) >= spec.minimum:
        return f"{spec.label} must be at least {spec.minimum}"
    if spec.maximum is not None and not float(value) <= spec.maximum:
        return f"{spec.label} must be at most {spec.maximum}"
    return None


def _is_number(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True
