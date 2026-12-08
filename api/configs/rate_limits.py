"""Operator ceilings for rate limits. Unset or 0 means no ceiling; workspace admins set values within them."""

from pydantic import Field
from pydantic_settings import BaseSettings


class RateLimitSettings(BaseSettings):
    RATE_LIMIT_CEILING_MESSAGES_PER_END_USER_PER_MINUTE: int = Field(
        default=0, ge=0, description="Highest messages per end user per minute a deployment may allow (0: none)."
    )
    RATE_LIMIT_CEILING_MESSAGES_PER_DEPLOYMENT_PER_MINUTE: int = Field(
        default=0, ge=0, description="Highest messages per deployment per minute a deployment may allow (0: none)."
    )
    RATE_LIMIT_CEILING_MAX_ACTIVE_RUNS: int = Field(
        default=0, ge=0, description="Highest number of answers a deployment may generate at once (0: none)."
    )
    RATE_LIMIT_CEILING_MESSAGES_PER_API_KEY_PER_MINUTE: int = Field(
        default=0, ge=0, description="Highest messages per API key per minute a deployment may allow (0: none)."
    )
    RATE_LIMIT_CEILING_SESSION_STARTS_PER_IP_PER_MINUTE: int = Field(
        default=0, ge=0, description="Highest session starts per IP per minute a deployment may allow (0: none)."
    )
