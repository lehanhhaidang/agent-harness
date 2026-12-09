"""Who may call a tool, and which calls need approval (spec P3-06, items 3, 4, and 7). Pure functions.

Sources: three modes per role as Claude for organizations has; approval that fails closed when arguments cannot
be read, as the OpenAI Agents SDK does; the least strict role wins, as knowledge access already works here.

Invariants:
- A role without a saved mode is blocked.
- A condition that cannot be judged (a missing argument, a type its operator does not fit) asks for approval.
- A condition is data, never an expression: nothing is evaluated as code.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from operator import contains, ge, gt, le, lt
from typing import Any

from enums.tool_policy import RuleMatch, RuleOperator, ToolMode

NUMBER_OPERATORS = frozenset(
    {RuleOperator.GREATER, RuleOperator.GREATER_OR_EQUAL, RuleOperator.LESS, RuleOperator.LESS_OR_EQUAL}
)
TEXT_OPERATORS = frozenset({RuleOperator.STARTS_WITH, RuleOperator.ENDS_WITH, RuleOperator.NOT_ENDS_WITH})
LIST_OPERATORS = frozenset({RuleOperator.IN, RuleOperator.NOT_IN})
SUBSTRING_OPERATORS = frozenset({RuleOperator.CONTAINS, RuleOperator.NOT_CONTAINS})
EMPTY_OPERATORS = frozenset({RuleOperator.IS_EMPTY, RuleOperator.IS_NOT_EMPTY})
MAX_RULES = 20


@dataclass(frozen=True, slots=True)
class ApprovalRule:
    argument: str
    """A top-level argument name, or a dotted path such as `body.amount`."""
    operator: RuleOperator
    value: Any = None
    """A list for `in` and `not_in`; unused for `is_empty` and `is_not_empty`."""


@dataclass(frozen=True, slots=True)
class ApprovalCondition:
    match: RuleMatch
    rules: tuple[ApprovalRule, ...]


@dataclass(frozen=True, slots=True)
class RoleMode:
    mode: ToolMode
    condition: ApprovalCondition | None = None
    """Only for `approval`: calls that do not match it run at once. None: every call waits."""


@dataclass(frozen=True, slots=True)
class CallPolicy:
    """The modes of one caller's roles, combined."""

    mode: ToolMode
    conditions: tuple[ApprovalCondition | None, ...] = ()
    """For `approval`: one per approving role; a None among them asks for approval every time."""

    def needs_approval(self, arguments: Mapping[str, Any]) -> bool:
        if self.mode is ToolMode.ALLOW:
            return False
        return any(condition is None or matches(condition, arguments) for condition in self.conditions)


def combined(modes: Iterable[RoleMode]) -> CallPolicy:
    """The least strict mode wins. Among approving roles, a call waits when any of their conditions matches."""
    known = list(modes)
    if any(m.mode is ToolMode.ALLOW for m in known):
        return CallPolicy(ToolMode.ALLOW)
    approving = tuple(m.condition for m in known if m.mode is ToolMode.APPROVAL)
    return CallPolicy(ToolMode.APPROVAL, approving) if approving else CallPolicy(ToolMode.BLOCKED)


# ---------- judging a call ----------


class _UnreadableError(Exception):
    """The rule cannot be judged for this value."""


def matches(condition: ApprovalCondition, arguments: Mapping[str, Any]) -> bool:
    """Whether the call needs approval. One rule that cannot be judged is enough to need it."""
    try:
        results = [_holds(rule, _at(arguments, rule.argument)) for rule in condition.rules]
    except _UnreadableError:
        return True
    if not results:
        return True
    return all(results) if condition.match is RuleMatch.ALL else any(results)


def _at(arguments: Mapping[str, Any], path: str) -> Any:
    if path in arguments:
        return arguments[path]
    value: Any = arguments
    for part in path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            raise _UnreadableError
        value = value[part]
    return value


def _holds(rule: ApprovalRule, value: Any) -> bool:
    """For a list argument, a rule about its elements holds when any element fits it."""
    operator = rule.operator
    if operator in EMPTY_OPERATORS:
        empty = value is None or (isinstance(value, str | list | Mapping) and len(value) == 0)
        return empty if operator is RuleOperator.IS_EMPTY else not empty
    if isinstance(value, list):
        if operator in SUBSTRING_OPERATORS:
            found = any(_equal(item, rule.value) for item in value)
            return found if operator is RuleOperator.CONTAINS else not found
        return any(_fits(operator, item, rule.value) for item in value)
    return _fits(operator, value, rule.value)


def _fits(operator: RuleOperator, value: Any, expected: Any) -> bool:
    if operator in NUMBER_OPERATORS:
        return NUMBERS[operator](_number(value), _number(expected))
    if operator in TEXT_OPERATORS or operator in SUBSTRING_OPERATORS:
        return TEXTS[operator](_text(value), _text(expected))
    if isinstance(value, list | Mapping) or value is None:
        raise _UnreadableError
    if operator in LIST_OPERATORS:
        if not isinstance(expected, list):
            raise _UnreadableError
        found = any(_equal(value, item) for item in expected)
        return found if operator is RuleOperator.IN else not found
    if not _comparable(value, expected):
        raise _UnreadableError
    same = _equal(value, expected)
    return same if operator is RuleOperator.EQUALS else not same


NUMBERS: dict[RuleOperator, Callable[[float, float], bool]] = {
    RuleOperator.GREATER: gt,
    RuleOperator.GREATER_OR_EQUAL: ge,
    RuleOperator.LESS: lt,
    RuleOperator.LESS_OR_EQUAL: le,
}
TEXTS: dict[RuleOperator, Callable[[str, str], bool]] = {
    RuleOperator.CONTAINS: contains,
    RuleOperator.NOT_CONTAINS: lambda a, b: b not in a,
    RuleOperator.STARTS_WITH: lambda a, b: a.startswith(b),
    RuleOperator.ENDS_WITH: lambda a, b: a.endswith(b),
    RuleOperator.NOT_ENDS_WITH: lambda a, b: not a.endswith(b),
}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _number(value: Any) -> float:
    if not _is_number(value) or value != value:
        raise _UnreadableError
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise _UnreadableError
    return value


def _comparable(a: Any, b: Any) -> bool:
    return (_is_number(a) and _is_number(b)) or type(a) is type(b)


def _equal(a: Any, b: Any) -> bool:
    """1 and 1.0 are equal; 1 and true are not."""
    return _comparable(a, b) and a == b


# ---------- checking a condition when it is saved ----------


def condition_problems(condition: ApprovalCondition, schema: Mapping[str, Any]) -> list[str]:
    """What is wrong with `condition` for a tool with this arguments schema; empty when it can be saved."""
    if not condition.rules:
        return ["A condition needs at least one rule."]
    if len(condition.rules) > MAX_RULES:
        return [f"A condition has at most {MAX_RULES} rules."]
    problems: list[str] = []
    for rule in condition.rules:
        found = _types_at(schema, rule.argument)
        if found is None:
            problems.append(f"The tool has no argument {rule.argument}.")
        elif not _operator_fits(rule.operator, found):
            problems.append(f"{rule.operator.value} does not fit the type of {rule.argument}.")
        elif not _value_fits(rule):
            problems.append(f"The value for {rule.argument} {rule.operator.value} has the wrong type.")
    return problems


ANY_TYPE = frozenset({"any"})


def _types_at(schema: Mapping[str, Any], path: str) -> frozenset[str] | None:
    """JSON types the argument may have; `any` when the schema leaves it open, None when it does not exist."""
    node = _resolved(schema, schema)
    properties = node.get("properties") or {}
    if path in properties:
        return _types(_resolved(properties[path], schema), schema)
    parts = path.split(".")
    for part in parts:
        properties = node.get("properties") or {}
        if part not in properties:
            return ANY_TYPE if _is_open(node) and part != parts[0] else None
        node = _resolved(properties[part], schema)
    return _types(node, schema)


def _is_open(node: Mapping[str, Any]) -> bool:
    """An object whose schema does not list its fields, such as a free-form body."""
    return not node.get("properties") and node.get("additionalProperties") is not False


def _resolved(node: Mapping[str, Any], root: Mapping[str, Any]) -> Mapping[str, Any]:
    """Follows local `$ref`s and steps into the one real branch of an optional value."""
    for _ in range(10):
        ref = node.get("$ref")
        branches = [b for b in (node.get("anyOf") or node.get("oneOf") or ()) if b.get("type") != "null"]
        if isinstance(ref, str) and ref.startswith("#/"):
            target: Any = root
            for part in ref[2:].split("/"):
                target = target.get(part, {}) if isinstance(target, Mapping) else {}
            node = target
        elif len(branches) == 1:
            node = branches[0]
        else:
            break
    return node


def _types(node: Mapping[str, Any], root: Mapping[str, Any]) -> frozenset[str]:
    """A list of scalars counts as its element type too, since rules look at its elements."""
    declared = node.get("type")
    names: Sequence[str] = [declared] if isinstance(declared, str) else declared or []
    found = {name for name in names if name != "null"}
    if not found and node.get("enum"):
        found = {"string"} if all(isinstance(v, str) for v in node["enum"]) else set()
    if "array" in found:
        items = node.get("items")
        found |= _types(_resolved(items, root), root) if isinstance(items, Mapping) else ANY_TYPE
    return frozenset(found) or ANY_TYPE


def _operator_fits(operator: RuleOperator, types: frozenset[str]) -> bool:
    if types & ANY_TYPE or operator in EMPTY_OPERATORS:
        return True
    if operator in NUMBER_OPERATORS:
        return bool(types & {"number", "integer"})
    if operator in TEXT_OPERATORS:
        return "string" in types
    if operator in SUBSTRING_OPERATORS:
        return bool(types & {"string", "array"})
    return bool(types & {"string", "number", "integer", "boolean"})


def _value_fits(rule: ApprovalRule) -> bool:
    value, operator = rule.value, rule.operator
    if operator in EMPTY_OPERATORS:
        return True
    if operator in NUMBER_OPERATORS:
        return _is_number(value)
    if operator in TEXT_OPERATORS:
        return isinstance(value, str) and value != ""
    if operator in LIST_OPERATORS:
        return isinstance(value, list) and bool(value) and all(isinstance(v, str | int | float) for v in value)
    return isinstance(value, str | int | float) and value != ""
