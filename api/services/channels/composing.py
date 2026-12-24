"""Turns a prepared text, its files, and its buttons into the messages to send (spec W10-04). Pure functions."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from services.channels.contracts import LinkButton, OutgoingFile, OutgoingMessage, ValueButton

PHOTO_MAX_BYTES = 10 * 1024 * 1024
"""What Telegram takes as a photo; a larger picture can still go as a document."""


MAX_BUTTON_DATA_BYTES = 64
"""What Telegram gives back when a button is pressed; Discord allows more."""


class ComposeError(Exception):
    """Something that cannot be sent as asked. Nothing was sent."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class Extras:
    """What a text is sent with. The defaults add nothing."""

    files: tuple[OutgoingFile, ...] = ()
    as_photo: bool = False
    caption: bool = False
    """Send the text and its only file as one message when the text fits."""
    silent: bool = False
    buttons: tuple[tuple[LinkButton | ValueButton, ...], ...] = ()
    """Rows of buttons, on the last message."""


def compose(parts: Sequence[OutgoingMessage], extras: Extras, *, caption_limit: int) -> list[OutgoingMessage]:
    """Raises `ComposeError` (`photo_invalid`, `button_invalid`)."""
    for row in extras.buttons:
        for button in row:
            _check_button(button)
    files = [replace(file, as_photo=True) if extras.as_photo else file for file in extras.files]
    for file in files:
        if file.as_photo:
            _check_photo(file)
    messages = list(parts)
    if extras.caption and len(files) == 1 and len(messages) == 1 and _length(messages[0].text) <= caption_limit:
        messages = [replace(messages[0], file=files[0])]
    else:
        messages += [OutgoingMessage("", file=file) for file in files]
    messages = [replace(message, silent=extras.silent) for message in messages]
    if messages:
        messages[-1] = replace(messages[-1], buttons=extras.buttons)
    return messages


def _length(text: str) -> int:
    """In UTF-16 units, as Telegram counts."""
    return len(text.encode("utf-16-le")) // 2


def _check_photo(file: OutgoingFile) -> None:
    head = file.data[:12]
    picture = head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")) or (head[:4] == b"RIFF" and head[8:] == b"WEBP")
    if not picture:
        raise ComposeError("photo_invalid", f"{file.name} is not a PNG, JPEG, or WebP picture. Send it as a file.")
    if len(file.data) > PHOTO_MAX_BYTES:
        raise ComposeError("photo_invalid", f"{file.name} is larger than 10 MB. Send it as a file.")


def _check_button(button: LinkButton | ValueButton) -> None:
    if not button.label.strip():
        raise ComposeError("button_invalid", "A button has no text.")
    if isinstance(button, ValueButton):
        if len(button.data.encode()) > MAX_BUTTON_DATA_BYTES:
            raise ComposeError("button_invalid", "The value of a button is longer than 61 bytes.")
        return
    try:
        parts = urlsplit(button.url)
    except ValueError:
        parts = urlsplit("")
    if parts.scheme not in {"http", "https", "tg"} or not parts.netloc or any(c.isspace() for c in button.url):
        raise ComposeError("button_invalid", f"The address of the button “{button.label}” is not a web address.")
