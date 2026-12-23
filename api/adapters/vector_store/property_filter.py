"""Conditions on document properties as PostgreSQL. Field names and values are always bound, never in the SQL text.

Values are compared as JSON holds them, so a stored value of another type is never cast and cannot fail a search.
A comparison with a missing value is NULL, which filters the document out unless the condition accepts that.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from domain.knowledge.properties import PropertyCondition
from enums.knowledge import PropertyOperator

_COMPARE = {
    PropertyOperator.IS: "=",
    PropertyOperator.IS_NOT: "<>",
    PropertyOperator.LT: "<",
    PropertyOperator.LTE: "<=",
    PropertyOperator.GT: ">",
    PropertyOperator.GTE: ">=",
}


def property_sql(
    conditions: Sequence[PropertyCondition], column: str = "d.properties", prefix: str = "property"
) -> tuple[str, dict[str, object]]:
    """The conditions joined with AND, and their parameters; `TRUE` without conditions.

    `column` and `prefix` are code constants. Date conditions must hold real dates: `today` is resolved before.
    """
    parts = []
    params: dict[str, object] = {}
    for index, condition in enumerate(conditions):
        name, value = f"{prefix}_{index}_field", f"{prefix}_{index}_value"
        params[name] = condition.field
        absent = f"{column} -> CAST(:{name} AS text) IS NULL"
        if condition.operator is PropertyOperator.EMPTY:
            parts.append(absent)
            continue
        if condition.operator is PropertyOperator.NOT_EMPTY:
            parts.append(f"NOT ({absent})")
            continue
        compared, params[value] = _comparison(condition, f"{column} {{}} CAST(:{name} AS text)", f":{value}")
        parts.append(f"({compared} OR {absent})" if condition.or_empty else f"({compared})")
    return " AND ".join(parts) or "TRUE", params


def _comparison(condition: PropertyCondition, stored: str, bound: str) -> tuple[str, object]:
    """`stored` takes the JSON operator: `->>` reads the value as text, `->` as JSON."""
    value = condition.value
    if isinstance(value, tuple):
        return f"{stored.format('->>')} = ANY(CAST({bound} AS text[]))", list(value)
    sign = _COMPARE[condition.operator]
    if isinstance(value, str):
        # Dates are `YYYY-MM-DD`, so byte order is date order.
        return f'({stored.format("->>")}) COLLATE "C" {sign} CAST({bound} AS text)', value
    json_value = f"({stored.format('->')})"
    number = f"to_jsonb(CAST(CAST({bound} AS text) AS numeric))"
    return f"jsonb_typeof({json_value}) = 'number' AND {json_value} {sign} {number}", repr(value)


def values_in_use(
    session: Session,
    base: tuple[UUID, UUID],
    names: Sequence[str],
    conditions: Sequence[PropertyCondition],
    limit: int,
) -> dict[str, list[str]]:
    """Up to `limit` different values of each field, in order, among enabled documents that pass `conditions`.

    `base` is the workspace and the knowledge base.
    """
    if not names:
        return {}
    where, params = property_sql(conditions)
    rows = session.execute(
        text(
            "SELECT f.name, used.value FROM unnest(CAST(:names AS text[])) AS f(name)"
            " CROSS JOIN LATERAL ("
            "  SELECT DISTINCT d.properties ->> f.name AS value FROM documents d"
            "  WHERE d.workspace_id = :workspace_id AND d.knowledge_base_id = :knowledge_base_id AND d.enabled"
            f"  AND d.properties -> f.name IS NOT NULL AND {where}"
            "  ORDER BY value LIMIT :limit) used"
            " ORDER BY f.name, used.value"
        ),
        params | {"names": list(names), "workspace_id": base[0], "knowledge_base_id": base[1], "limit": limit},
    )
    found: dict[str, list[str]] = {}
    for name, value in rows:
        found.setdefault(name, []).append(value)
    return found
