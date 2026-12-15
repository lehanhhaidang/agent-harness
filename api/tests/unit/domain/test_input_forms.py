"""What an input request may ask and what an answer must hold (spec P4-01, items 9 and 10)."""

from typing import Any

import pytest

from domain.inputs.forms import (
    PROVIDED,
    InputProblemError,
    check_choice,
    check_options,
    check_schema,
    check_values,
    masked,
    public_schema,
    secret_handlers,
)


def form(**properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(properties)[:1]}


KEY_FORM = form(
    provider={"type": "string", "enum": ["openai", "openrouter"], "title": "Provider"},
    api_key={"type": "string", "format": "secret", "handler": "provider_credential", "title": "API key"},
)


def test_a_form_in_the_mcp_subset_is_accepted() -> None:
    check_schema(
        form(
            email={"type": "string", "format": "email", "maxLength": 100},
            day={"type": "string", "format": "date"},
            seats={"type": "integer", "minimum": 1, "maximum": 9},
            ok={"type": "boolean", "default": True},
            team={"type": "string", "oneOf": [{"const": "s", "title": "Sales"}, {"const": "h", "title": "HR"}]},
            tags={"type": "array", "items": {"type": "string", "enum": ["a", "b"]}, "maxItems": 2},
        ),
        secrets_allowed=False,
    )


@pytest.mark.parametrize(
    ("schema", "field"),
    [
        ({"type": "object", "properties": {}}, "schema"),
        (form(**{f"f{n}": {"type": "boolean"} for n in range(11)}), "schema"),
        (form(nested={"type": "object", "properties": {}}), "nested"),
        (form(**{"bad name": {"type": "string"}}), "bad name"),
        (form(x={"type": "string", "pattern": ".*"}), "x"),
        (form(x={"type": "string", "format": "phone"}), "x"),
        (form(x={"type": "string", "handler": "provider_credential"}), "x"),
    ],
)
def test_a_form_outside_the_subset_is_refused(schema: dict[str, Any], field: str) -> None:
    with pytest.raises(InputProblemError) as raised:
        check_schema(schema, secrets_allowed=True)
    assert raised.value.field == field


def test_only_the_harness_may_ask_for_secrets() -> None:
    check_schema(KEY_FORM, secrets_allowed=True)
    with pytest.raises(InputProblemError, match="secret fields can only be asked by the harness"):
        check_schema(KEY_FORM, secrets_allowed=False)
    unnamed = form(key={"type": "string", "format": "secret"})
    with pytest.raises(InputProblemError, match="names a handler"):
        check_schema(unnamed, secrets_allowed=True)


def test_handler_names_stay_internal() -> None:
    assert secret_handlers(KEY_FORM) == {"api_key": "provider_credential"}
    assert "handler" not in public_schema(KEY_FORM)["properties"]["api_key"]


@pytest.mark.parametrize(
    ("options", "ok"),
    [
        ([("a", "A")], False),
        ([("a", "A"), ("a", "B")], False),
        ([("a", "A"), ("b", "")], False),
        ([(str(n), str(n)) for n in range(11)], False),
        ([("a", "A"), ("b", "B")], True),
    ],
)
def test_options_of_a_choice(options: list[tuple[str, str]], ok: bool) -> None:
    if ok:
        check_options(options)
    else:
        with pytest.raises(InputProblemError):
            check_options(options)


def test_a_choice_answer_holds_offered_ids() -> None:
    assert check_choice({"choice": ["b"]}, ["a", "b"], multiple=False) == {"choice": ["b"]}
    assert check_choice({"choice": ["a", "b"]}, ["a", "b"], multiple=True) == {"choice": ["a", "b"]}
    for bad in ({"choice": ["a", "b"]}, {"choice": ["c"]}, {"choice": []}, {}, {"choice": ["a"], "x": 1}):
        with pytest.raises(InputProblemError):
            check_choice(bad, ["a", "b"], multiple=False)


@pytest.mark.parametrize(
    ("values", "field", "rule"),
    [
        ({}, "provider", "is required"),
        ({"provider": "azure"}, "provider", "must be one of the choices"),
        ({"provider": "openai", "extra": 1}, "extra", "is not a field of this form"),
        ({"provider": 5}, "provider", "must be text"),
    ],
)
def test_values_are_checked_against_the_form(values: dict[str, Any], field: str, rule: str) -> None:
    with pytest.raises(InputProblemError) as raised:
        check_values(KEY_FORM, values)
    assert (raised.value.field, raised.value.rule) == (field, rule)
    assert "azure" not in str(raised.value)


@pytest.mark.parametrize(
    ("field", "value", "ok"),
    [
        ({"type": "string", "format": "email"}, "a@b.co", True),
        ({"type": "string", "format": "email"}, "nope", False),
        ({"type": "string", "format": "uri"}, "https://x.io/a", True),
        ({"type": "string", "format": "uri"}, "x.io", False),
        ({"type": "string", "format": "date"}, "2026-12-16", True),
        ({"type": "string", "format": "date"}, "16/12/2026", False),
        ({"type": "string", "minLength": 2}, "a", False),
        ({"type": "integer", "minimum": 1}, 0, False),
        ({"type": "integer"}, 1.5, False),
        ({"type": "number", "maximum": 2}, 1.5, True),
        ({"type": "number"}, True, False),
        ({"type": "boolean"}, "yes", False),
        ({"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}, ["a", "a"], False),
        ({"type": "array", "items": {"type": "string", "enum": ["a", "b"]}, "minItems": 1}, ["b"], True),
    ],
)
def test_each_type_and_rule(field: dict[str, Any], value: Any, ok: bool) -> None:
    schema = form(x=field)
    if ok:
        assert check_values(schema, {"x": value}) == {"x": value}
    else:
        with pytest.raises(InputProblemError):
            check_values(schema, {"x": value})


def test_secret_values_are_masked() -> None:
    values = {"provider": "openai", "api_key": "sk-live-123"}
    assert masked(values, ["api_key"]) == {"provider": "openai", "api_key": PROVIDED}
