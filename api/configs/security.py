"""Security settings: the master key and the optional setup password."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings

MIN_SECRET_KEY_LENGTH = 32


class SecuritySettings(BaseSettings):
    HARNESS_SECRET_KEY: SecretStr = Field(
        description=(
            "Master key. Encrypts provider credentials and signs session tokens. "
            "Changing it makes stored credentials unreadable."
        ),
        min_length=MIN_SECRET_KEY_LENGTH,
    )
    INIT_PASSWORD: SecretStr | None = Field(
        default=None,
        description="When set, the first-run setup page asks for it before creating the owner. None disables the gate.",
    )
