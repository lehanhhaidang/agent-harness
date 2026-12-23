"""Property fields, values, and conditions: what is accepted and how it is normalized."""

from datetime import date

import pytest

from domain.knowledge.properties import (
    InvalidPropertyError,
    PropertyCondition,
    PropertyField,
    check_changes,
    check_conditions,
    check_fields,
    resolve_today,
)
from enums.knowledge import PropertyOperator, PropertyType

STATUS = PropertyField("status", PropertyType.TEXT)
PRICE = PropertyField("price", PropertyType.NUMBER)
UNTIL = PropertyField("effective_to", PropertyType.DATE)
FIELDS = (STATUS, PRICE, UNTIL)
IS, IN, GTE, EMPTY = PropertyOperator.IS, PropertyOperator.IN, PropertyOperator.GTE, PropertyOperator.EMPTY


@pytest.mark.parametrize("name", ["", "Status", "1st", "end-date", "a" * 41, "trạng_thái", "x; drop"])
def test_field_names_are_simple_identifiers(name: str) -> None:
    with pytest.raises(InvalidPropertyError):
        check_fields([PropertyField(name, PropertyType.TEXT)])


def test_at_most_twenty_fields_each_name_once() -> None:
    twenty = [PropertyField(f"f{i}", PropertyType.TEXT) for i in range(20)]

    assert check_fields(twenty) == tuple(twenty)
    with pytest.raises(InvalidPropertyError, match="at most 20"):
        check_fields([*twenty, STATUS])
    with pytest.raises(InvalidPropertyError, match="twice"):
        check_fields([STATUS, PropertyField("status", PropertyType.DATE)])


def test_values_are_normalized_and_blank_ones_removed() -> None:
    changes = {"status": "  còn \n hiệu lực ", "price": 1200000, "effective_to": " 2027-01-01 "}

    assert check_changes(FIELDS, changes) == {
        "status": "còn hiệu lực",
        "price": 1200000,
        "effective_to": "2027-01-01",
    }
    assert check_changes(FIELDS, {"status": " ", "price": None}) == {"status": None, "price": None}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("status", "x" * 201),
        ("status", 5),
        ("price", "5"),
        ("price", True),
        ("price", float("nan")),
        ("effective_to", "01/02/2027"),
        ("effective_to", "2027-02-30"),
        ("effective_to", "today"),
        ("other", "x"),
        ("other", None),
    ],
)
def test_values_of_another_type_or_field_are_refused(name: str, value: str | float | None) -> None:
    with pytest.raises(InvalidPropertyError, match=name):
        check_changes(FIELDS, {name: value})


@pytest.mark.parametrize(
    "condition",
    [
        PropertyCondition("team", IS, "HR"),
        PropertyCondition("status", GTE, "a"),
        PropertyCondition("status", IS, None),
        PropertyCondition("status", IS, ("a", "b")),
        PropertyCondition("status", IN, "a"),
        PropertyCondition("status", IN, ()),
        PropertyCondition("price", IN, ("1",)),
        PropertyCondition("price", IS, "1"),
        PropertyCondition("effective_to", GTE, "tomorrow"),
    ],
)
def test_conditions_that_do_not_fit_the_field_are_refused(condition: PropertyCondition) -> None:
    with pytest.raises(InvalidPropertyError):
        check_conditions(FIELDS, [condition])


def test_conditions_are_normalized() -> None:
    checked = check_conditions(
        FIELDS,
        [
            PropertyCondition("status", IN, (" a ", "a", "b")),
            PropertyCondition("effective_to", GTE, "Today", or_empty=True),
            PropertyCondition("price", EMPTY, 5, or_empty=True),
        ],
    )

    assert checked == (
        PropertyCondition("status", IN, ("a", "b")),
        PropertyCondition("effective_to", GTE, "today", or_empty=True),
        PropertyCondition("price", EMPTY),
    )


def test_not_empty_never_also_accepts_empty() -> None:
    [checked] = check_conditions(FIELDS, [PropertyCondition("status", PropertyOperator.NOT_EMPTY, or_empty=True)])

    assert not checked.accepts_no_value


def test_today_is_a_date_only_on_date_fields() -> None:
    conditions = (PropertyCondition("status", IS, "today"), PropertyCondition("effective_to", GTE, "today"))

    resolved = resolve_today(FIELDS, conditions, date(2026, 12, 23))

    assert [c.value for c in resolved] == ["today", "2026-12-23"]
