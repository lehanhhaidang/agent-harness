"""Decode text files whose encoding is not declared.

UTF-8 (with or without BOM) and BOM-marked UTF-16 are tried first, since they are certain;
otherwise charset-normalizer picks the most plausible encoding (it recognizes Vietnamese
cp1258 and the CJK encodings).
"""

import codecs

from charset_normalizer import from_bytes

from services.ingestion.contracts import ReadError, ReadFailure

_BOMS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))


def decode_text(data: bytes) -> str:
    """Raises `ReadError(UNREADABLE)` when no encoding fits."""
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            return data.decode(encoding)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    best = from_bytes(data).best()
    if best is None:
        raise ReadError(ReadFailure.UNREADABLE)
    return str(best)
