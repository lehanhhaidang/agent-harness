"""Provider credentials and workspace-owned custom OpenAI-compatible providers."""

from uuid import UUID

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import MODEL_LENGTH, PROVIDER_LENGTH, URL_LENGTH
from models.types import JSONColumn, LongText, StringUUID

PROVIDER_NAME_LENGTH = PROVIDER_LENGTH
CUSTOM_PROVIDER_SLUG_LENGTH = 48
CUSTOM_PROVIDER_LABEL_LENGTH = 120


class ProviderCredential(IdMixin, TimestampMixin, TypeBase):
    """Invariant: `encrypted_values` is ciphertext bound to (`workspace_id`, `provider`); never plaintext."""

    __tablename__ = "provider_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(PROVIDER_NAME_LENGTH))
    encrypted_values: Mapped[str] = mapped_column(LongText)
    added_models: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    """Model IDs saved by the workspace admin for this built-in provider."""
    removed_models: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    """Built-in suggested model IDs hidden by the workspace admin."""


class WorkspaceDefaultEmbedding(IdMixin, TimestampMixin, TypeBase):
    """The embedding model new knowledge bases of a workspace start with. Absent: chosen automatically."""

    __tablename__ = "workspace_default_embeddings"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    provider: Mapped[str] = mapped_column(String(PROVIDER_NAME_LENGTH))
    model: Mapped[str] = mapped_column(String(MODEL_LENGTH))


class CustomProvider(IdMixin, TimestampMixin, TypeBase):
    """A workspace-owned OpenAI-compatible model endpoint exposed as `custom:<slug>`.

    Invariant: `encrypted_api_key` is AES-GCM ciphertext bound to (`workspace_id`, `id`) when set; never plaintext.
    """

    __tablename__ = "custom_providers"
    __table_args__ = (UniqueConstraint("workspace_id", "slug"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(CUSTOM_PROVIDER_SLUG_LENGTH))
    label: Mapped[str] = mapped_column(String(CUSTOM_PROVIDER_LABEL_LENGTH))
    base_url: Mapped[str] = mapped_column(String(URL_LENGTH))
    encrypted_api_key: Mapped[str | None] = mapped_column(LongText, default=None)
    models: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)


class ModelContextWindow(IdMixin, TimestampMixin, TypeBase):
    """The context window an admin entered for a model, used instead of the detected one."""

    __tablename__ = "model_context_windows"
    __table_args__ = (UniqueConstraint("workspace_id", "provider", "model"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(PROVIDER_NAME_LENGTH))
    model: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    tokens: Mapped[int] = mapped_column(Integer)
