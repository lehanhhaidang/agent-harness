"""Deployment surface kinds."""

from enum import StrEnum


class DeploymentKind(StrEnum):
    WIDGET = "widget"
    CONSOLE = "console"
    STANDALONE = "standalone"
    API = "api"
