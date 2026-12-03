"""Detect Vietnamese text typed in a legacy font encoding (TCVN3/ABC, VNI).

Text made with such fonts comes out of any reader as Latin-1 look-alikes: "Hà Nội" becomes
"Hµ Néi" (TCVN3) or "Haø Noäi" (VNI). Only re-saving the source in Unicode or OCR fixes it,
so the document gets a warning. This is a heuristic for a warning, never a reason to refuse.

TCVN3 puts tone-marked vowels on Latin-1 symbols that ordinary text almost never contains
(µ ¸ ¶ · ¹ ¨ © ® ª « ¬). VNI writes a base vowel followed by a separate tone or vowel-mark
glyph, several of which (ø û ï ä ö ë ü) Unicode Vietnamese never uses after a vowel. Genuine
Unicode Vietnamese has many letters from U+1EA0..U+1EF9 and ă â đ ê ô ơ ư, which the legacy
text lacks, and the ratio between the two decides.
"""

import re

_TCVN3_STRONG = frozenset("µ¸¶·¹¨©®ª«¬")
"""Latin-1 symbols TCVN3 uses for Vietnamese letters that ordinary text almost never contains."""
_VNI_PATTERN = re.compile(r"[aeiouyAEIOUY][øûïäöëü]")
_UNICODE_VIETNAMESE = re.compile(r"[Ạ-ỹăâđêôơưĂÂĐÊÔƠƯ]")
MIN_MARKERS = 5
"""Fewer legacy markers than this is too little evidence (a stray symbol, a name)."""


def looks_like_legacy_vietnamese(text: str) -> bool:
    """True when the text carries more legacy-font markers than genuine Unicode Vietnamese letters."""
    markers = sum(1 for ch in text if ch in _TCVN3_STRONG) + len(_VNI_PATTERN.findall(text))
    if markers < MIN_MARKERS:
        return False
    genuine = len(_UNICODE_VIETNAMESE.findall(text))
    return markers > genuine
