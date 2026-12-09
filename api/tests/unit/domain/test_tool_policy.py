"""Role modes and approval conditions (spec P3-06, items 3, 4, and 7)."""

import pytest

from domain.tools.policy import ApprovalCondition, ApprovalRule, RoleMode, combined, condition_problems, matches
from enums.tool_policy import RuleMatch, RuleOperator, ToolMode

ALLOW, APPROVAL, BLOCKED = (RoleMode(m) for m in (ToolMode.ALLOW, ToolMode.APPROVAL, ToolMode.BLOCKED))


def condition(*rules: tuple, match: RuleMatch = RuleMatch.ANY) -> ApprovalCondition:
    return ApprovalCondition(match, tuple(ApprovalRule(a, RuleOperator(o), *v) for a, o, *v in rules))


OVER_100 = condition(("amount", ">", 100))


@pytest.mark.parametrize(
    ("modes", "mode", "waits"),
    [
        ([], ToolMode.BLOCKED, False),
        ([BLOCKED], ToolMode.BLOCKED, False),
        ([BLOCKED, APPROVAL], ToolMode.APPROVAL, True),
        ([BLOCKED, APPROVAL, ALLOW], ToolMode.ALLOW, False),
        ([RoleMode(ToolMode.APPROVAL, OVER_100)], ToolMode.APPROVAL, False),
        ([RoleMode(ToolMode.APPROVAL, OVER_100), APPROVAL], ToolMode.APPROVAL, True),
        ([RoleMode(ToolMode.APPROVAL, OVER_100), ALLOW], ToolMode.ALLOW, False),
    ],
)
def test_the_least_strict_role_wins(modes, mode, waits) -> None:
    policy = combined(modes)

    assert policy.mode is mode
    assert policy.needs_approval({"amount": 5}) is waits


@pytest.mark.parametrize(
    ("rule", "arguments", "expected"),
    [
        (("amount", ">", 100), {"amount": 100.5}, True),
        (("amount", ">", 100), {"amount": 100}, False),
        (("amount", ">=", 100), {"amount": 100}, True),
        (("amount", "<", 0), {"amount": -1}, True),
        (("amount", "<=", 0), {"amount": 1}, False),
        (("kind", "=", "refund"), {"kind": "refund"}, True),
        (("kind", "!=", "refund"), {"kind": "refund"}, False),
        (("count", "=", 1), {"count": 1.0}, True),
        (("kind", "in", ["a", "b"]), {"kind": "b"}, True),
        (("kind", "not_in", ["a", "b"]), {"kind": "b"}, False),
        (("title", "contains", "urgent"), {"title": "very urgent"}, True),
        (("title", "not_contains", "urgent"), {"title": "calm"}, True),
        (("to", "starts_with", "ceo@"), {"to": "ceo@example.com"}, True),
        (("to", "ends_with", "@evil.example"), {"to": "a@example.com"}, False),
        (("note", "is_empty"), {"note": ""}, True),
        (("note", "is_not_empty"), {"note": "x"}, True),
        (("body.amount", ">", 100), {"body": {"amount": 500}}, True),
        (("a.b", "=", "x"), {"a.b": "x"}, True),
    ],
)
def test_operators(rule, arguments, expected) -> None:
    assert matches(condition(rule), arguments) is expected


def test_a_list_argument_matches_when_any_element_does() -> None:
    outside = condition(("to", "not_ends_with", "@example.com"))

    assert not matches(outside, {"to": ["a@example.com", "b@example.com"]})
    assert matches(outside, {"to": ["a@example.com", "x@evil.example"]})
    assert matches(condition(("tags", "contains", "vip")), {"tags": ["new", "vip"]})
    assert not matches(condition(("tags", "contains", "vip")), {"tags": ["vip2"]})


def test_all_and_any() -> None:
    rules = (("amount", ">", 100), ("kind", "=", "refund"))

    assert matches(condition(*rules), {"amount": 500, "kind": "x"})
    assert not matches(condition(*rules, match=RuleMatch.ALL), {"amount": 500, "kind": "x"})
    assert matches(condition(*rules, match=RuleMatch.ALL), {"amount": 500, "kind": "refund"})


@pytest.mark.parametrize(
    ("rule", "arguments"),
    [
        (("amount", ">", 100), {}),
        (("amount", ">", 100), {"amount": "5"}),
        (("amount", ">", 100), {"amount": None}),
        (("amount", ">", 100), {"amount": True}),
        (("amount", ">", 100), {"amount": float("nan")}),
        (("amount", "!=", 5), {"amount": "5"}),
        (("kind", "=", "x"), {"kind": {"a": 1}}),
        (("kind", "not_in", ["x"]), {"kind": None}),
        (("body.amount", ">", 100), {"body": "text"}),
        (("to", "ends_with", "x"), {"to": [1]}),
        (("note", "is_not_empty"), {}),
    ],
)
def test_what_cannot_be_judged_needs_approval(rule, arguments) -> None:
    assert matches(condition(rule), arguments)
    harmless = ("other", "=", "never")
    assert matches(condition(harmless, rule, match=RuleMatch.ALL), {"other": "x", **arguments})


SCHEMA = {
    "type": "object",
    "properties": {
        "amount": {"type": "number"},
        "to": {"type": "array", "items": {"type": "string"}},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "body": {"$ref": "#/$defs/Body"},
        "free": {"type": "object"},
        "open": {},
    },
    "$defs": {"Body": {"type": "object", "properties": {"total": {"type": "integer"}}}},
}


@pytest.mark.parametrize(
    ("rule", "ok"),
    [
        (("amount", ">", 100), True),
        (("amount", ">", "100"), False),
        (("amount", "ends_with", "x"), False),
        (("amount", "=", 5), True),
        (("to", "not_ends_with", "@example.com"), True),
        (("to", ">", 5), False),
        (("note", "contains", "x"), True),
        (("note", "contains", ""), False),
        (("note", "in", "x"), False),
        (("note", "in", ["x"]), True),
        (("body.total", ">=", 1), True),
        (("body.missing", "=", 1), False),
        (("free.anything", "=", 1), True),
        (("open", "ends_with", "x"), True),
        (("missing", "is_empty"), False),
        (("note", "is_empty"), True),
    ],
)
def test_a_condition_is_checked_against_the_tools_schema(rule, ok) -> None:
    assert (condition_problems(condition(rule), SCHEMA) == []) is ok


def test_a_condition_needs_between_one_and_twenty_rules() -> None:
    assert condition_problems(condition(), SCHEMA)
    assert condition_problems(condition(*[("amount", ">", 1)] * 21), SCHEMA)
