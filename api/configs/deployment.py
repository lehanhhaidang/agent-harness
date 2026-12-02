"""Deployment settings: what the process is and how it logs."""

from enum import StrEnum

from pydantic import Field
from pydantic_settings import BaseSettings


class DeploymentEnvironment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class DeploymentSettings(BaseSettings):
    APP_NAME: str = Field(default="agent-harness", description="Name reported by the health endpoint and logs.")
    APP_VERSION: str = Field(default="0.1.0", description="Version reported by the health endpoint.")
    APP_ENV: DeploymentEnvironment = Field(
        default=DeploymentEnvironment.DEVELOPMENT,
        description="Deployment environment; production disables debug-only behavior.",
    )
    LOG_LEVEL: str = Field(default="INFO", description="Root log level.")
