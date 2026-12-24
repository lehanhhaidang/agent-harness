"""Reading server-sent events (spec W11-07)."""

import pytest

from libs.sse import EventReader, EventTooLargeError, ServerEvent

STREAM = (
    b'\xef\xbb\xbf: hello\r\nretry: 1500\r\nid: 7\r\ndata: {\r\ndata:  "a": 1}\r\n\r\n'
    b"event: tick\ndata: x\n\nid\ndata\n\nevent: none\n\ndata: \xe1\xbb\x9f\r\rdata: open"
)
EVENTS = [ServerEvent('{\n "a": 1}'), ServerEvent("x", "tick"), ServerEvent(""), ServerEvent("ở")]


@pytest.mark.parametrize("size", [1, 2, 3, 7, 1000])
def test_events_however_the_bytes_are_cut(size: int) -> None:
    reader = EventReader(1000)
    chunks = [STREAM[at : at + size] for at in range(0, len(STREAM), size)]
    assert [event for chunk in chunks for event in reader.feed(chunk)] == EVENTS
    assert (reader.retry_seconds, reader.last_id) == (1.5, "")


def test_the_last_id_stays_until_another_one() -> None:
    reader = EventReader(1000, "3")
    assert reader.last_id == "3"
    list(reader.feed(b"id: 4\ndata: a\n\ndata: b\n\nretry: soon\nid: a\0b\n\n"))
    assert (reader.last_id, reader.retry_seconds) == ("4", None)


@pytest.mark.parametrize("chunk", [b"data: " + b"x" * 60, b"data: 123456789\n" * 4])
def test_an_event_without_end(chunk: bytes) -> None:
    with pytest.raises(EventTooLargeError):
        list(EventReader(50).feed(chunk))


def test_many_small_events_are_fine() -> None:
    assert len(list(EventReader(50).feed(b"data: 123456789\n\n" * 40))) == 40
