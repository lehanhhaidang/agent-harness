"""Workflow node types, run states, and triggers (spec P4-05)."""

from enum import StrEnum


class NodeType(StrEnum):
    FILTER = "filter"
    START = "start"
    AGENT = "agent"
    LLM = "llm"
    TOOL = "tool"
    KNOWLEDGE = "knowledge"
    CONDITION = "condition"
    FOR_EACH = "for_each"
    LOOP = "loop"
    """Repeat one step until a condition holds, waiting between rounds (spec P4-10)."""
    ASK = "ask"
    """Ask a person: an approval or a question answered in the Approvals inbox."""
    TEMPLATE = "template"
    SEND = "send"
    """Send a message through a channel connection (spec P4-08, part B)."""
    END = "end"


class WorkflowRunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    STOPPED = "stopped"


class NodeRunStatus(StrEnum):
    RUNNING = "running"
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class RunTrigger(StrEnum):
    MANUAL = "manual"
    TEST = "test"
    """A run of the draft from the canvas."""
    SCHEDULE = "schedule"
    WEBHOOK = "webhook"


class WorkflowRequestStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ANSWERED = "answered"
    DECLINED = "declined"
    EXPIRED = "expired"
