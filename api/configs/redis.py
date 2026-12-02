"""Redis connection settings. Redis is the Celery broker, cache, rate limiter, and event stream store."""

from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings


class RedisSettings(BaseSettings):
    REDIS_HOST: str = Field(default="localhost")
    REDIS_PORT: int = Field(default=6379)
    REDIS_PASSWORD: SecretStr | None = Field(default=None, description="None means Redis has no password.")
    REDIS_DB: int = Field(default=0)

    @computed_field
    @property
    def REDIS_URL(self) -> str:  # noqa: N802 - settings use upper-case names
        """Connection URL; includes the password only when one is set."""
        auth = f":{self.REDIS_PASSWORD.get_secret_value()}@" if self.REDIS_PASSWORD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
