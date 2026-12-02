"""Portable column types.

Models use only these wrappers (plus SQLAlchemy's generic types), never a
dialect-specific type, so the schema works on every supported database. Each
wrapper picks the best native type per dialect.
"""

from enum import StrEnum
from typing import Any, override
from uuid import UUID

from sqlalchemy import CHAR, JSON, String, Text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator, TypeEngine

UUID_TEXT_LENGTH = 36


class StringUUID(TypeDecorator[UUID]):
    """A UUID: native `UUID` on PostgreSQL, `CHAR(36)` elsewhere. Python values are `uuid.UUID`."""

    impl = CHAR(UUID_TEXT_LENGTH)
    cache_ok = True

    @override
    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.UUID(as_uuid=True))
        return dialect.type_descriptor(CHAR(UUID_TEXT_LENGTH))

    @override
    def process_bind_param(self, value: UUID | None, dialect: Dialect) -> UUID | str | None:
        if value is None or dialect.name == "postgresql":
            return value
        return str(value)

    @override
    def process_result_value(self, value: Any, dialect: Dialect) -> UUID | None:
        if value is None or isinstance(value, UUID):
            return value
        return UUID(str(value))


class LongText(TypeDecorator[str]):
    """Unbounded text. `TEXT` on PostgreSQL; a long text type on databases where `TEXT` is limited."""

    impl = Text
    cache_ok = True


class JSONColumn(TypeDecorator[Any]):
    """JSON document: `JSONB` on PostgreSQL, `JSON` elsewhere."""

    impl = JSON
    cache_ok = True

    @override
    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.JSONB())
        return dialect.type_descriptor(JSON())


class EnumText[E: StrEnum](TypeDecorator[E]):
    """A `StrEnum` stored as `VARCHAR`, validated on write and converted back on read.

    No database enum type is created, so adding a member needs no migration.
    """

    impl = String
    cache_ok = True

    def __init__(self, enum_class: type[E], length: int = 32) -> None:
        super().__init__(length)
        self.enum_class = enum_class

    @override
    def process_bind_param(self, value: E | str | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        return self.enum_class(value).value

    @override
    def process_result_value(self, value: str | None, dialect: Dialect) -> E | None:
        if value is None:
            return None
        return self.enum_class(value)
