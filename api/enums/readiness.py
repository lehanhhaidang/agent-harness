"""Readiness check codes emitted by the readiness slice and surfaced in the Admin UI."""

from enum import StrEnum


class ReadinessCheckCode(StrEnum):
    """Stable identifier for each readiness check shown on an agent's Overview page."""

    MODEL_MISSING = "model_missing"
    PROMPT_UNPUBLISHED = "prompt_unpublished"
    KNOWLEDGE_NOT_INDEXED = "knowledge_not_indexed"
    AGENT_DRIVEN_WITHOUT_KNOWLEDGE_TOOL = "agent_driven_without_knowledge_tool"
    TOOL_UNAVAILABLE = "tool_unavailable"
    TOOL_BLOCKED = "tool_blocked"
    TOOL_CHANGED = "tool_changed"
    TOOL_NESTED_APPROVAL = "tool_nested_approval"
    MANY_TOOLS = "many_tools"
    WIDGET_NO_ENTRY = "widget_no_entry"
    NO_DEPLOYMENT = "no_deployment"
    CONNECTION_BROKEN = "connection_broken"
