"""How a text, its files, and buttons become messages (spec W10-04, items 1-4)."""

import pytest

from services.channels.composing import PHOTO_MAX_BYTES, ComposeError, Extras, compose
from services.channels.contracts import LinkButton, OutgoingFile, OutgoingMessage, ValueButton

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 8
CHART = OutgoingFile("chart.png", PNG)
OPEN = ((LinkButton("Open", "https://example.com/btc"),),)


def texts(*parts: str) -> list[OutgoingMessage]:
    return [OutgoingMessage(p) for p in parts]


def test_without_extras_nothing_changes() -> None:
    assert compose(texts("a", "b"), Extras(), caption_limit=10) == texts("a", "b")
    [_, file] = compose(texts("a"), Extras(files=(CHART,)), caption_limit=10)
    assert file == OutgoingMessage("", file=CHART)


def test_one_file_and_a_short_text_become_one_message() -> None:
    bold = OutgoingMessage("Gold", formatting=({"type": "bold", "offset": 0, "length": 4},))

    [message] = compose([bold], Extras(files=(CHART,), caption=True), caption_limit=4)

    assert (message.text, message.formatting, message.file) == ("Gold", bold.formatting, CHART)


@pytest.mark.parametrize(
    ("parts", "files"),
    [
        (("too long",), (CHART,)),
        (("😀😀x",), (CHART,)),  # an emoji counts twice, as the platform counts
        (("a", "b"), (CHART,)),
        (("a",), (CHART, CHART)),
    ],
)
def test_otherwise_the_text_goes_first_and_is_not_cut(parts: tuple[str, ...], files: tuple[OutgoingFile, ...]) -> None:
    sent = compose(texts(*parts), Extras(files=files, caption=True), caption_limit=4)

    assert [m.text for m in sent] == [*parts, *("" for _ in files)]
    assert [m.file for m in sent] == [*(None for _ in parts), *files]


def test_buttons_go_on_the_last_message_and_silence_on_all() -> None:
    sent = compose(texts("a", "b"), Extras(buttons=OPEN, silent=True), caption_limit=4)

    assert [m.buttons for m in sent] == [(), OPEN]
    assert all(m.silent for m in sent)


@pytest.mark.parametrize("data", [PNG, b"\xff\xd8\xff\xe0data", b"RIFF1234WEBPdata"])
def test_pictures_are_sent_as_photos(data: bytes) -> None:
    [_, photo] = compose(texts("a"), Extras(files=(OutgoingFile("x", data),), as_photo=True), caption_limit=4)
    assert photo.file is not None
    assert photo.file.as_photo


@pytest.mark.parametrize("data", [b"<svg/>", b"GIF89a", b"RIFF1234WAVE", PNG + b"0" * PHOTO_MAX_BYTES])
def test_anything_else_is_not_a_photo(data: bytes) -> None:
    with pytest.raises(ComposeError) as error:
        compose(texts("a"), Extras(files=(OutgoingFile("x", data),), as_photo=True), caption_limit=4)
    assert error.value.code == "photo_invalid"


@pytest.mark.parametrize("url", ["", "javascript:alert(1)", "example.com", "https://", "http://a b"])
def test_a_button_needs_a_web_address(url: str) -> None:
    with pytest.raises(ComposeError) as error:
        compose(texts("a"), Extras(buttons=((LinkButton("Open", url),),)), caption_limit=4)
    assert error.value.code == "button_invalid"


def test_a_button_needs_a_text_and_may_open_telegram() -> None:
    with pytest.raises(ComposeError):
        compose(texts("a"), Extras(buttons=((LinkButton(" ", "https://a.example"),),)), caption_limit=4)
    assert compose(texts("a"), Extras(buttons=((LinkButton("Me", "tg://user?id=1"),),)), caption_limit=4)


def test_a_value_must_fit_in_what_a_chat_app_gives_back() -> None:
    fits = Extras(buttons=((ValueButton("Yes", "wf:" + "é" * 30 + "x"),),))
    assert compose(texts("a"), fits, caption_limit=4)[-1].buttons == fits.buttons
    with pytest.raises(ComposeError) as error:
        compose(texts("a"), Extras(buttons=((ValueButton("Yes", "wf:" + "é" * 31),),)), caption_limit=4)
    assert error.value.code == "button_invalid"
