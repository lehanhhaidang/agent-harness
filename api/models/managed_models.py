"""Provider keys of the installation, the models they lend to workspaces, and what those models used."""

from datetime import date
from uuid import UUID

from sqlalchemy import BigInteger, Date, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.providers import ManagedModelKind
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import MODEL_LENGTH, PROVIDER_LENGTH
from models.types import EnumText, LongText, StringUUID

LABEL_LENGTH = 120


class SystemCredential(IdMixin, TimestampMixin, TypeBase):
    """Belongs to no workspace. Invariant: `encrypted_values` is ciphertext bound to the row's id; never plaintext."""

    __tablename__ = "system_credentials"

    provider: Mapped[str] = mapped_column(String(PROVIDER_LENGTH))
    label: Mapped[str] = mapped_column(String(LABEL_LENGTH), unique=True)
    encrypted_values: Mapped[str] = mapped_column(LongText)


class WorkspaceManagedModel(IdMixin, TimestampMixin, TypeBase):
    """The workspace knows only `alias`; the key and the real model behind it are the system admin's."""

    __tablename__ = "workspace_managed_models"
    __table_args__ = (UniqueConstraint("workspace_id", "alias"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    alias: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    kind: Mapped[ManagedModelKind] = mapped_column(EnumText(ManagedModelKind))
    system_credential_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("system_credentials.id", ondelete="RESTRICT"), index=True
    )
    upstream_model: Mapped[str] = mapped_column(String(MODEL_LENGTH))


class WorkspaceModelUsage(IdMixin, TimestampMixin, TypeBase):
    """Tokens lent models used in one calendar month (UTC): one row per alias and the real model it stood for."""

    __tablename__ = "workspace_model_usage"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "month", "alias", "provider", "upstream_model", name="uq_workspace_model_usage_month"
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    month: Mapped[date] = mapped_column(Date)
    """The first day of the month."""
    alias: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    provider: Mapped[str] = mapped_column(String(PROVIDER_LENGTH))
    upstream_model: Mapped[str] = mapped_column(String(MODEL_LENGTH))
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class WorkspaceQuota(IdMixin, TimestampMixin, TypeBase):
    """Limits the system admin set for one workspace. No row, or an empty column: the default. 0: no limit."""

    __tablename__ = "workspace_quotas"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    monthly_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    """Input and output tokens of lent models together."""
    agents: Mapped[int | None] = mapped_column(BigInteger, default=None)
    knowledge_bases: Mapped[int | None] = mapped_column(BigInteger, default=None)
    documents: Mapped[int | None] = mapped_column(BigInteger, default=None)
    storage_mb: Mapped[int | None] = mapped_column(BigInteger, default=None)
