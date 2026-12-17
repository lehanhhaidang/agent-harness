"""Workflow Tool step arguments typed from the tool's schema (domain/tools/arguments.py)."""

import pytest

from domain.tools.arguments import ArgumentTypeError, typed_arguments

SCHEMA = {
    "type": "object",
    "required": ["query"],
    "properties": {
        "query": {"type": "string"},
        "lenses": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}], "default": None},
        "window_days": {"type": "integer", "minimum": 1},
        "ratio": {"type": "number"},
        "strict": {"type": "boolean"},
        "matches": {"type": "array", "items": {"$ref": "#/$defs/Match"}},
        "filter": {"$ref": "#/$defs/Filter"},
        "view": {"enum": ["unscored", "scored"]},
        "anything": {},
    },
}


def test_text_becomes_the_declared_types() -> None:
    typed = typed_arguments(
        SCHEMA,
        {
            "query": "42",
            "lenses": '["fullstack", "ai"]',
            "window_days": " 2 ",
            "ratio": "0.5",
            "strict": "True",
            "matches": '[{"job_id": 1, "score": 80}]',
            "filter": '{"min": 3}',
            "view": "scored",
            "anything": "[1]",
        },
    )

    assert typed == {
        "query": "42",
        "lenses": ["fullstack", "ai"],
        "window_days": 2,
        "ratio": 0.5,
        "strict": True,
        "matches": [{"job_id": 1, "score": 80}],
        "filter": {"min": 3},
        "view": "scored",
        "anything": "[1]",
    }


def test_values_that_already_have_a_type_are_kept() -> None:
    lenses = ["fullstack"]

    assert typed_arguments(SCHEMA, {"lenses": lenses, "window_days": 3})["lenses"] is lenses


def test_an_empty_optional_argument_is_left_out_but_a_required_one_is_sent() -> None:
    assert typed_arguments(SCHEMA, {"lenses": " ", "query": ""}) == {"query": ""}


@pytest.mark.parametrize(
    ("name", "text", "said"),
    [
        ("lenses", "fullstack", "a list"),
        ("lenses", '{"a": 1}', "a list"),
        ("window_days", "two", "a whole number"),
        ("window_days", "2.5", "a whole number"),
        ("strict", "yes", "true or false"),
        ("filter", "[1]", "an object"),
    ],
)
def test_text_that_cannot_be_read_names_the_argument(name: str, text: str, said: str) -> None:
    with pytest.raises(ArgumentTypeError, match=f"`{name}` must be {said}"):
        typed_arguments(SCHEMA, {name: text})


def test_a_schema_without_properties_keeps_everything() -> None:
    assert typed_arguments({}, {"a": "[1]"}) == {"a": "[1]"}
