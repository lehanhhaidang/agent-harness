"""Property fields and conditions as stored JSON."""

from collections.abc import Iterable, Mapping
from typing import Any

from domain.knowledge.properties import PropertyCondition, PropertyField
from enums.knowledge import PropertyOperator, PropertyType


def fields_json(fields: Iterable[PropertyField]) -> list[dict[str, Any]]:
    return [{"name": f.name, "type": f.type.value} for f in fields]


def fields_of(data: Iterable[Mapping[str, Any]]) -> tuple[PropertyField, ...]:
    return tuple(PropertyField(str(f["name"]), PropertyType(f["type"])) for f in data)


def conditions_json(conditions: Iterable[PropertyCondition]) -> list[dict[str, Any]]:
    return [
        {
            "field": c.field,
            "operator": c.operator.value,
            "value": list(c.value) if isinstance(c.value, tuple) else c.value,
            "or_empty": c.or_empty,
        }
        for c in conditions
    ]


def conditions_of(data: Iterable[Mapping[str, Any]]) -> tuple[PropertyCondition, ...]:
    return tuple(
        PropertyCondition(
            field=str(c["field"]),
            operator=PropertyOperator(c["operator"]),
            value=tuple(c["value"]) if isinstance(c["value"], list) else c["value"],
            or_empty=bool(c["or_empty"]),
        )
        for c in data
    )
