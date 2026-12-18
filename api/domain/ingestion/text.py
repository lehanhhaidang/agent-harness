"""Text normalization applied to every extracted text and every query.

Vietnamese letters have several valid code point sequences (macOS often stores decomposed
forms), so comparisons, hashes, and keyword matches only agree when both sides use NFC.
Invariant: `normalize_text` is idempotent.
"""

import re
import unicodedata

from domain.ingestion.tokens import CJK_LETTERS

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))
"""Zero-width spaces and joiners, word joiner, byte order mark, soft hyphen."""
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f￾￿]")
_SPACES = re.compile(r"[ \t   -   　]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_CJK_PUNCTUATION = "\u3001-\u303f\uff00-\uffef"
_CJK = f"{CJK_LETTERS}{_CJK_PUNCTUATION}"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}]) (?=[{_CJK}])")
"""A space between two Chinese or Japanese characters. Their text has none; OCR (Tesseract) adds one
between every character, which would break keyword bigrams."""


def normalize_text(text: str) -> str:
    """NFC; line endings as `\\n`; no control or zero-width characters; runs of spaces collapsed.

    Line breaks are kept (at most one blank line in a row), because chunking splits on them.
    The ideographic space (U+3000) becomes a plain space like any other horizontal space, and a
    space between two Chinese or Japanese characters is removed (OCR output adds them).
    """
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text.translate(_ZERO_WIDTH))
    lines = (_CJK_GAP.sub("", _SPACES.sub(" ", line)).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
