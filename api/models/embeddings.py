"""Cached document embeddings and the embedding usage ledger.

The cache is keyed by workspace, so no workspace reads another's entries. The ledger keeps one
row per billed provider call and survives document deletion, for quotas and billing.
"""

from uuid import UUID

from sqlalchemy import ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.providers import EmbeddingPurpose
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import HASH_LENGTH, MODEL_LENGTH, PROVIDER_LENGTH
from models.types import EnumText, StringUUID


class EmbeddingCacheEntry(IdMixin, TimestampMixin, TypeBase):
    """`vector` is unit length, little-endian float32 (see `libs.vectors`)."""

    __tablename__ = "embedding_cache"
    __table_args__ = (UniqueConstraint("workspace_id", "provider", "model", "content_hash"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(PROVIDER_LENGTH))
    model: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    content_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    """SHA-256 of the embedded text, hex."""
    dimension: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)


class EmbeddingUsage(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "embedding_usage"
    __table_args__ = (Index("ix_embedding_usage_workspace_created", "workspace_id", "created_at"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(PROVIDER_LENGTH))
    model: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    purpose: Mapped[EmbeddingPurpose] = mapped_column(EnumText(EmbeddingPurpose))
    input_tokens: Mapped[int] = mapped_column(Integer)
    knowledge_base_id: Mapped[UUID | None] = mapped_column(StringUUID, default=None)
    """Not a foreign key: usage outlives the knowledge base it was spent on."""
