"""Settings of the whole installation. Not scoped by workspace: only the system admin reads or writes them."""

from uuid import UUID

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import JSONColumn, StringUUID

SECTION_LENGTH = 32


class SystemSetting(IdMixin, TimestampMixin, TypeBase):
    """One section of settings (for example `sign_up`). No row means the section's defaults."""

    __tablename__ = "system_settings"

    section: Mapped[str] = mapped_column(String(SECTION_LENGTH), unique=True)
    value: Mapped[dict] = mapped_column(JSONColumn, default_factory=dict)
    updated_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )
