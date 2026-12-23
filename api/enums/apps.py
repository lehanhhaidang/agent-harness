"""Enums of the apps slice."""

from enum import StrEnum


class AppUseKind(StrEnum):
    """What keeps an app from being deleted."""

    WORKFLOW = "workflow"
    AGENT = "agent"
    """Another app that calls this one as a tool."""
    EVALUATION = "evaluation"
    """An evaluation of the app that has not ended."""
