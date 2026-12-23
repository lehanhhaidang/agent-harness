"""Credentials that workflow HTTP requests carry, saved once per workspace."""

from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.http_credentials import HttpCredentialKind
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import EnumText, JSONColumn, LongText, StringUUID

CREDENTIAL_NAME_LENGTH = 100


class HttpCredential(IdMixin, TimestampMixin, TypeBase):
    """Invariant: `encrypted_values` is ciphertext bound to (`workspace_id`, `id`); never plaintext."""

    __tablename__ = "http_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(CREDENTIAL_NAME_LENGTH))
    kind: Mapped[HttpCredentialKind] = mapped_column(EnumText(HttpCredentialKind))
    allowed_hosts: Mapped[list[str]] = mapped_column(JSONColumn)
    encrypted_values: Mapped[str] = mapped_column(LongText)
