"""Steps for one service each: their settings, and the values an operation gets (spec W11-01)."""

from typing import Any

import pytest

from domain.workflows.nodes import settings_problems
from domain.workflows.service_nodes import FieldKind, InvalidValueError, ServiceField, values_for
from enums.workflows import NodeType


def codes(kind: NodeType, **settings: Any) -> list[tuple[str, str]]:
    return sorted(p if isinstance(p, tuple) else (p, "setting_invalid") for p in settings_problems(kind, settings))


PRICE = {"operation": "price", "coin_ids": "bitcoin", "currencies": "usd, vnd"}


def test_an_operation_asks_for_its_own_fields() -> None:
    assert codes(NodeType.COINGECKO, **PRICE) == []
    assert codes(NodeType.COINGECKO, operation="price") == [
        ("coin_ids", "setting_required"),
        ("currencies", "setting_required"),
    ]
    assert codes(NodeType.COINGECKO, operation="fly") == [("operation", "setting_invalid")]


def test_a_field_counts_only_when_what_it_depends_on_is_chosen() -> None:
    by_contract = {"operation": "price", "search_by": "contract", "currencies": "usd"}
    assert codes(NodeType.COINGECKO, **by_contract) == [("contract_addresses", "setting_required")]
    assert codes(NodeType.COINGECKO, **by_contract, contract_addresses="0x1") == []


def test_wrong_values_and_unknown_settings() -> None:
    markets = {"operation": "markets", "currency": "usd"}
    assert codes(NodeType.COINGECKO, **markets, limit=0) == [("limit", "setting_invalid")]
    assert codes(NodeType.COINGECKO, **markets, limit="{{start.inputs.n}}") == []
    assert codes(NodeType.COINGECKO, **markets, order="random") == [("order", "setting_invalid")]
    assert codes(NodeType.COINGECKO, **markets, secret="x") == [("secret", "setting_invalid")]
    assert codes(NodeType.COINGECKO, **markets, credential_id="not an id") == [("credential_id", "setting_invalid")]


SCOPE = {"rows": {"names": ["a", "b"], "n": 3, "flag": True, "text": "x, y"}}


@pytest.mark.parametrize(
    ("kind", "raw", "expected"),
    [
        (FieldKind.TEXT, "n={{rows.n}}", "n=3"),
        (FieldKind.NUMBER, "{{rows.n}}", 3),
        (FieldKind.NUMBER, "2.5", 2.5),
        (FieldKind.FLAG, "{{rows.flag}}", True),
        (FieldKind.LIST, "{{rows.names}}", ["a", "b"]),
        (FieldKind.LIST, "{{rows.text}}", ["x", "y"]),
        (FieldKind.LIST, '["1", 2]', ["1", 2]),
        (FieldKind.LIST, ["{{rows.n}}", "z"], [3, "z"]),
        (FieldKind.JSON, {"a": "{{rows.names}}"}, {"a": ["a", "b"]}),
        (FieldKind.JSON, "[1, {{rows.n}}]", [1, 3]),
    ],
)
def test_values(kind: FieldKind, raw: Any, expected: Any) -> None:
    assert values_for([ServiceField("f", kind)], {"f": raw}, SCOPE) == {"f": expected}


def test_values_that_do_not_fit() -> None:
    for kind, raw in ((FieldKind.NUMBER, "ten"), (FieldKind.JSON, "{oops"), (FieldKind.FLAG, "maybe")):
        with pytest.raises(InvalidValueError):
            values_for([ServiceField("f", kind)], {"f": raw}, {})


def test_defaults_fill_in_and_empty_options_are_left_out() -> None:
    fields = [ServiceField("limit", FieldKind.NUMBER, default=100), ServiceField("order", FieldKind.TEXT)]
    assert values_for(fields, {"order": ""}, {}) == {"limit": 100}
