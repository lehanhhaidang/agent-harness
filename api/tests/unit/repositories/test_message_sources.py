"""Message sources as JSON: what is stored comes back, and rows from before headings still load."""

from uuid import uuid4

from repositories.chat.chat_repository import source_json, source_record
from services.chat.contracts import MessageSource


def test_the_heading_is_stored_and_old_rows_load_without_one() -> None:
    source = MessageSource(1, uuid4(), uuid4(), "law.pdf", uuid4(), 3, 0.5, "Text", heading="Chapter 1 > Leave")

    stored = source_json(source)
    assert source_record(stored) == source

    del stored["heading"]
    assert source_record(stored).heading == ""
