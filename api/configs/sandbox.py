"""Operator settings for the code sandbox (spec P3-05). The `sandbox` process reads its own environment
(`sandbox_service/`), not these."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class SandboxSettings(BaseSettings):
    SANDBOX_URL: str | None = Field(
        default=None,
        description="Internal address of the `sandbox` service; unset makes the built-in sandbox unavailable.",
    )
    SANDBOX_API_KEY: SecretStr | None = Field(
        default=None, description="Key the `sandbox` service expects; unset reads `SANDBOX_KEY_FILE`."
    )
    SANDBOX_KEY_FILE: str = Field(
        default="storage/sandbox/key", description="File in which the `sandbox` service leaves its generated key."
    )
    SANDBOX_MAX_TIMEOUT_SECONDS: int = Field(
        default=25,
        gt=0,
        le=120,
        description="Longest run an admin may allow. Keep it below `CHAT_TOOL_TIMEOUT_SECONDS`, which ends any call.",
    )
    SANDBOX_MAX_MEMORY_MB: int = Field(
        default=512, gt=0, le=2048, description="Most memory an admin may allow per run."
    )
    SANDBOX_MAX_OUTPUT_CHARS: int = Field(
        default=100_000, gt=0, le=1_000_000, description="Most output an admin may allow per run."
    )
