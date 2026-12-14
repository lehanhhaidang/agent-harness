"""Security settings: the master key and the optional setup password."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings

MIN_SECRET_KEY_LENGTH = 32


class SecuritySettings(BaseSettings):
    HARNESS_SECRET_KEY: SecretStr | None = Field(
        default=None,
        description=(
            "Master key. Encrypts provider credentials and signs session tokens. "
            "Changing it makes stored credentials unreadable. Empty: a key is generated "
            "on first start and kept in HARNESS_SECRET_KEY_FILE."
        ),
        min_length=MIN_SECRET_KEY_LENGTH,
    )
    HARNESS_SECRET_KEY_FILE: str = Field(
        default="storage/secret_key",
        description=(
            "Where the generated master key is kept when HARNESS_SECRET_KEY is empty. "
            "Every process (api, worker) must see the same file; back it up with the database."
        ),
    )
    INIT_PASSWORD: SecretStr | None = Field(
        default=None,
        description="When set, the first-run setup page asks for it before creating the owner. None disables the gate.",
    )

    @field_validator("HARNESS_SECRET_KEY", mode="before")
    @classmethod
    def _empty_means_generated(cls, value: object) -> object:
        """`HARNESS_SECRET_KEY=` in an env file means "not set", not a key of length 0."""
        return None if value == "" else value
