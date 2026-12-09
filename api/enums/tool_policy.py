"""Enumerations of the tool policy slice (spec P3-06)."""

from enum import StrEnum


class ToolMode(StrEnum):
    """What a role may do with a tool attached to its app. A role without a saved mode is `blocked`."""

    ALLOW = "allow"
    APPROVAL = "approval"
    BLOCKED = "blocked"


class ToolApprover(StrEnum):
    ADMIN = "admin"
    END_USER = "end_user"
    """The person chatting confirms the call."""


class RuleMatch(StrEnum):
    ALL = "all"
    ANY = "any"


class RuleOperator(StrEnum):
    EQUALS = "="
    NOT_EQUALS = "!="
    GREATER = ">"
    GREATER_OR_EQUAL = ">="
    LESS = "<"
    LESS_OR_EQUAL = "<="
    IN = "in"
    NOT_IN = "not_in"
    CONTAINS = "contains"
    NOT_CONTAINS = "not_contains"
    STARTS_WITH = "starts_with"
    ENDS_WITH = "ends_with"
    NOT_ENDS_WITH = "not_ends_with"
    IS_EMPTY = "is_empty"
    IS_NOT_EMPTY = "is_not_empty"
