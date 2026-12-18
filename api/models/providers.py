"""Provider credentials, one row per workspace and provider."""

from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import PROVIDER_LENGTH
from models.types import LongText, StringUUID

PROVIDER_NAME_LENGTH = PROVIDER_LENGTH


class ProviderCredential(IdMixin, TimestampMixin, TypeBase):
    """Invariant: `encrypted_values` is ciphertext bound to (`workspace_id`, `provider`); never plaintext."""

    __tablename__ = "provider_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(PROVIDER_NAME_LENGTH))
    encrypted_values: Mapped[str] = mapped_column(LongText)
