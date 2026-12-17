"""Variable references in workflow settings: `{{node_key.field}}` (spec P4-05, item 3). Pure functions."""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

REFERENCE = re.compile(r"\{\{\s*([A-Za-z][A-Za-z0-9_]*)((?:\.[A-Za-z0-9_]+)*)\s*\}\}")
"""A reference: the node key, then dotted fields. Whitespace inside the braces is allowed."""
ITEM, INDEX = "item", "index"
"""The current item and its position, inside a For-each step."""
ROUND, RESULT = "round", "result"
"""Inside a Loop: the round (1, 2, ...), and in its `until` rules this round's step outputs (spec P4-10)."""
LOOP_NAMES = frozenset({ITEM, INDEX, ROUND, RESULT})


@dataclass(frozen=True, slots=True)
class Reference:
    node: str
    path: tuple[str, ...]
    """The fields after the node key, such as `("inputs", "topic")`; empty for `{{item}}`."""


def references(text: str) -> Iterator[Reference]:
    for match in REFERENCE.finditer(text):
        path = tuple(part for part in match.group(2).split(".") if part)
        yield Reference(match.group(1), path)


def texts_in(value: Any) -> Iterator[str]:
    """Every string inside a setting value, however nested in lists and objects."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from texts_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from texts_in(item)
