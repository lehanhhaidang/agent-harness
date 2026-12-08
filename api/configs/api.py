"""Headless `/v1` API settings. Values are suggested defaults."""

from pydantic import Field
from pydantic_settings import BaseSettings


class ApiSettings(BaseSettings):
    API_BLOCKING_TIMEOUT_SECONDS: int = Field(
        default=120, gt=0, description="How long a blocking /v1 request waits for the answer before 504."
    )
    API_MAX_KEYS_PER_DEPLOYMENT: int = Field(default=10, gt=0, description="Most API keys an api deployment may have.")
