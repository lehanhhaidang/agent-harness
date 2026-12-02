"""Main database connection settings.

PostgreSQL is the only tested database for now; the type is still explicit so a
MySQL-compatible database can be added without renaming settings.
"""

from enum import StrEnum
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings


class DatabaseType(StrEnum):
    POSTGRESQL = "postgresql"


_DRIVERS: dict[DatabaseType, str] = {
    DatabaseType.POSTGRESQL: "postgresql+psycopg",
}


class DatabaseSettings(BaseSettings):
    DB_TYPE: DatabaseType = Field(default=DatabaseType.POSTGRESQL, description="Main database engine.")
    DB_HOST: str = Field(default="localhost")
    DB_PORT: int = Field(default=5432)
    DB_USERNAME: str = Field(default="harness")
    DB_PASSWORD: SecretStr = Field(default=SecretStr("harness"))
    DB_DATABASE: str = Field(default="harness")

    @computed_field
    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:  # noqa: N802 - settings use upper-case names
        """Connection URL with the username and password URL-encoded."""
        credentials = f"{quote_plus(self.DB_USERNAME)}:{quote_plus(self.DB_PASSWORD.get_secret_value())}"
        return f"{_DRIVERS[self.DB_TYPE]}://{credentials}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_DATABASE}"
