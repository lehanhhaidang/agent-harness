"""Portable column types, exercised on SQLite (the non-PostgreSQL code paths)."""

from enum import StrEnum
from uuid import UUID

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, insert, select
from sqlalchemy.exc import StatementError

from libs.ids import new_id
from models.types import EnumText, JSONColumn, StringUUID


class Color(StrEnum):
    RED = "red"
    BLUE = "blue"


metadata = MetaData()
sample = Table(
    "sample",
    metadata,
    Column("pk", Integer, primary_key=True),
    Column("uid", StringUUID),
    Column("color", EnumText(Color)),
    Column("doc", JSONColumn),
)


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    return engine


def test_values_round_trip(engine) -> None:
    uid = new_id()
    with engine.begin() as conn:
        conn.execute(insert(sample).values(pk=1, uid=uid, color=Color.BLUE, doc={"a": [1, 2]}))
        row = conn.execute(select(sample)).one()

    assert isinstance(row.uid, UUID)
    assert row.uid == uid
    assert row.color is Color.BLUE
    assert row.doc == {"a": [1, 2]}


def test_enum_text_rejects_unknown_values(engine) -> None:
    with engine.begin() as conn, pytest.raises(StatementError):
        conn.execute(insert(sample).values(pk=2, color="green"))


def test_new_ids_are_version_7_and_ordered() -> None:
    first, second = new_id(), new_id()

    assert first.version == 7
    assert first < second
