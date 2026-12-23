"""Enumerations of the audit log (spec P3-07, item 11)."""

from enum import StrEnum


class AuditActor(StrEnum):
    """Who did it. `MODEL` calls tools for a run; `SYSTEM` applies a timeout."""

    ACCOUNT = "account"
    END_USER = "end_user"
    MODEL = "model"
    SYSTEM = "system"


class AuditAction(StrEnum):
    TOOL_CALL_ALLOWED = "tool_call.allowed"
    TOOL_CALL_REFUSED = "tool_call.refused"
    TOOL_CALL_SUCCEEDED = "tool_call.succeeded"
    TOOL_CALL_FAILED = "tool_call.failed"
    TOOL_CALL_OUTCOME_UNKNOWN = "tool_call.outcome_unknown"
    TOOL_CALL_TESTED = "tool_call.tested"
    """An admin tried a tool outside a chat."""
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_APPROVED = "approval.approved"
    APPROVAL_REJECTED = "approval.rejected"
    APPROVAL_EXPIRED = "approval.expired"
    APPROVAL_CANCELLED = "approval.cancelled"
    INPUT_REQUESTED = "input.requested"
    INPUT_ANSWERED = "input.answered"
    INPUT_DECLINED = "input.declined"
    INPUT_CANCELLED = "input.cancelled"
    INPUT_EXPIRED = "input.expired"
    AGENT_DELETED = "agent.deleted"
    WORKFLOW_PUBLISHED = "workflow.published"
    WORKFLOW_TURNED_ON = "workflow.turned_on"
    WORKFLOW_TURNED_OFF = "workflow.turned_off"
    WORKFLOW_RUN_STARTED = "workflow.run_started"
    TOOL_ATTACHED = "config.tool_attached"
    TOOL_DETACHED = "config.tool_detached"
    TOOL_POLICY_CHANGED = "config.tool_policy_changed"
    MCP_TOOLS_APPROVED = "config.mcp_tools_approved"
