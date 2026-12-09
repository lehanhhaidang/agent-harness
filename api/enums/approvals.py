"""Enumerations of the approvals slice (spec P3-07)."""

from enum import StrEnum


class ApprovalStatus(StrEnum):
    """`PENDING` → one of the others. Decided states never change."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class ToolExecutionStatus(StrEnum):
    """`STARTED` → `SUCCEEDED` or `FAILED`. One left at `STARTED` may or may not have happened."""

    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
