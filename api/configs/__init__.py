"""Settings, read only by the composition root.

Settings come from environment variables (and `api/.env` in development). Only
infrastructure and the master key live here; everything else is stored in the
database and edited in the Admin UI.
"""

from pydantic_settings import SettingsConfigDict

from configs.api import ApiSettings
from configs.auth import AuthSettings
from configs.chat import ChatSettings
from configs.database import DatabaseSettings, DatabaseType
from configs.deployment import DeploymentEnvironment, DeploymentSettings
from configs.evaluation import EvaluationSettings
from configs.mcp import McpSettings
from configs.outbound import OutboundSettings
from configs.rate_limits import RateLimitSettings
from configs.readers import ReaderSettings
from configs.redis import RedisSettings
from configs.sandbox import SandboxSettings
from configs.security import SecuritySettings
from configs.storage import StorageSettings
from configs.workflows import WorkflowSettings


class HarnessSettings(
    DeploymentSettings,
    DatabaseSettings,
    RedisSettings,
    SecuritySettings,
    AuthSettings,
    ChatSettings,
    McpSettings,
    SandboxSettings,
    EvaluationSettings,
    ApiSettings,
    RateLimitSettings,
    OutboundSettings,
    StorageSettings,
    ReaderSettings,
    WorkflowSettings,
):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", frozen=True, validate_by_name=True
    )


__all__ = [
    "DatabaseType",
    "DeploymentEnvironment",
    "HarnessSettings",
]
