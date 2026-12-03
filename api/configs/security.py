"""Security settings: the master key and the optional setup password.

The master key was named `HARNESS_SECRET_KEY` before the project became Beso Harness. The old
names are still read (the new ones win), because a deployment that loses its key can no longer
decrypt the provider credentials it stored.
"""

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings

MIN_SECRET_KEY_LENGTH = 32


class SecuritySettings(BaseSettings):
    BESO_SECRET_KEY: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("BESO_SECRET_KEY", "HARNESS_SECRET_KEY"),
        description=(
            "Master key. Encrypts provider credentials and signs session tokens. "
            "Changing it makes stored credentials unreadable. Empty: a key is generated "
            "on first start and kept in BESO_SECRET_KEY_FILE. The old name HARNESS_SECRET_KEY is still read."
        ),
        min_length=MIN_SECRET_KEY_LENGTH,
    )
    BESO_SECRET_KEY_FILE: str = Field(
        default="storage/secret_key",
        validation_alias=AliasChoices("BESO_SECRET_KEY_FILE", "HARNESS_SECRET_KEY_FILE"),
        description=(
            "Where the generated master key is kept when BESO_SECRET_KEY is empty. "
            "Every process (api, worker) must see the same file; back it up with the database."
        ),
    )
    INIT_PASSWORD: SecretStr | None = Field(
        default=None,
        description="When set, the first-run setup page asks for it before creating the owner. None disables the gate.",
    )

    @field_validator("BESO_SECRET_KEY", mode="before")
    @classmethod
    def _empty_means_generated(cls, value: object) -> object:
        """`BESO_SECRET_KEY=` in an env file means "not set", not a key of length 0."""
        return None if value == "" else value
