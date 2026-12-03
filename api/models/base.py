"""Declarative base shared by every table.

Invariants:
- Every table has a UUIDv7 `id`, generated in the application.
- `created_at` and `updated_at` are timezone-aware UTC timestamps.
- Constraint and index names follow `NAMING_CONVENTION`, so migrations stay stable across databases.
"""

from datetime import datetime
from typing import ClassVar
from uuid import UUID

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column

from libs.clock import utcnow
from libs.ids import new_id
from models.types import StringUUID

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


RUNTIME_TABLE_PREFIXES = ("kb_index_",)
"""Tables created at run time by the vector store (one per knowledge base), not by migrations."""


def is_runtime_table(name: str | None) -> bool:
    return name is not None and name.startswith(RUNTIME_TABLE_PREFIXES)


class TypeBase(MappedAsDataclass, DeclarativeBase, kw_only=True):
    metadata: ClassVar[MetaData] = MetaData(naming_convention=NAMING_CONVENTION)


class IdMixin(MappedAsDataclass):
    id: Mapped[UUID] = mapped_column(StringUUID, primary_key=True, default_factory=new_id, init=False)


class TimestampMixin(MappedAsDataclass):
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default_factory=utcnow, server_default=func.now(), init=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default_factory=utcnow,
        server_default=func.now(),
        onupdate=utcnow,
        init=False,
    )
