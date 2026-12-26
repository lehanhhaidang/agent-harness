"""Enumerations of the approvals slice: approvals and the other input requests (specs P3-07 and P4-01)."""

from enum import StrEnum


class ApprovalStatus(StrEnum):
    """`PENDING` → one of the others. Decided states never change.

    `APPROVED` and `REJECTED` end an approval; `ANSWERED` and `DECLINED` end a question; `CANCELLED` ends either.
    """

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ANSWERED = "answered"
    DECLINED = "declined"
    CANCELLED = "cancelled"


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class InputKind(StrEnum):
    """What an input request asks for. `APPROVAL` comes from the tool policy; the others from a tool.

    `WORKFLOW` asks nobody: the call waits until a workflow run ends (spec W10-03). It is never shown to a person."""

    APPROVAL = "approval"
    CONFIRM = "confirm"
    CHOOSE = "choose"
    FORM = "form"
    WORKFLOW = "workflow"


class InputAsker(StrEnum):
    """Who raised an input request: the tool policy (an approval), a built-in tool, or the model (`ask_user`)."""

    POLICY = "policy"
    TOOL = "tool"
    MODEL = "model"


class InputAction(StrEnum):
    """How a person answers, as in MCP elicitation: with values, with a no, or by dismissing the question."""

    ACCEPT = "accept"
    DECLINE = "decline"
    CANCEL = "cancel"


class ToolExecutionStatus(StrEnum):
    """`STARTED` → `SUCCEEDED` or `FAILED`. One left at `STARTED` may or may not have happened."""

    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
