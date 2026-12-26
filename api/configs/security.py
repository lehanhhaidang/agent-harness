"""Security settings: the master key and the optional setup password."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings

MIN_SECRET_KEY_LENGTH = 32


class SecuritySettings(BaseSettings):
    DAWKEEP_SECRET_KEY: SecretStr | None = Field(
        default=None,
        description=(
            "Master key. Encrypts provider credentials and signs session tokens. "
            "Changing it makes stored credentials unreadable. Empty: a key is generated "
            "on first start and kept in DAWKEEP_SECRET_KEY_FILE."
        ),
        min_length=MIN_SECRET_KEY_LENGTH,
    )
    DAWKEEP_SECRET_KEY_FILE: str = Field(
        default="storage/secret_key",
        description=(
            "Where the generated master key is kept when DAWKEEP_SECRET_KEY is empty. "
            "Every process (api, worker) must see the same file; back it up with the database."
        ),
    )
    HARNESS_SECRET_KEY: SecretStr | None = Field(
        default=None,
        description="Old name of DAWKEEP_SECRET_KEY. Read only to refuse a start that would leave the key unused.",
    )
    HARNESS_SECRET_KEY_FILE: str | None = Field(
        default=None,
        description="Old name of DAWKEEP_SECRET_KEY_FILE. Read only to refuse a start that would leave it unused.",
    )
    INIT_PASSWORD: SecretStr | None = Field(
        default=None,
        description="When set, the first-run setup page asks for it before creating the owner. None disables the gate.",
    )

    @field_validator("DAWKEEP_SECRET_KEY", "HARNESS_SECRET_KEY", "HARNESS_SECRET_KEY_FILE", mode="before")
    @classmethod
    def _empty_means_generated(cls, value: object) -> object:
        """`DAWKEEP_SECRET_KEY=` in an env file means "not set", not a key of length 0."""
        return None if value == "" else value
