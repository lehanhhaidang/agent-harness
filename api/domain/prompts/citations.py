"""Citations a model writes in its answer (spec P4-16, pure functions).

The model sees every knowledge chunk with a short id and cites it as `[src:ID]`. The id comes from the chunk itself,
so the same chunk has the same id in every search of a run. Readers never see it: `[src:ID]` becomes `[1]`.
"""

import re
from collections.abc import Callable
from hashlib import sha256
from uuid import UUID

REF_LENGTH = 6
MAX_MARKER_CHARS = 200
"""An unfinished marker longer than this is ordinary text."""

CITATION_GUIDANCE = (
    "When a statement comes from a source, cite it right after the statement as [src:ID], with the id of that "
    "<source> tag, for example [src:3f9a2c]. Put each source in its own brackets. Cite only the sources you used, "
    "never invent an id, and do not cite greetings, general knowledge, or your own reasoning. Do not add a list of "
    "sources and do not mention the ids in any other way."
)

_ONE = rf"[0-9a-f]{{{REF_LENGTH}}}"
_REF = re.compile(_ONE, re.IGNORECASE)
_MARKER = re.compile(
    rf"[ \t]*[\[【]\s*src:\s*{_ONE}(?:\s*[,;]?\s*(?:src:\s*)?{_ONE})*\s*[\]】]",
    re.IGNORECASE,
)
_UNFINISHED = re.compile(r"[ \t]*(?:[\[【]\s*(?:s|sr|src|src:[0-9a-fsr:,;\s]*)?)?\Z", re.IGNORECASE)


def source_ref(knowledge_base_id: UUID, segment_id: UUID | None, name: str, content: str) -> str:
    """The id of a chunk in the prompt. A record of an external knowledge base has no segment, so its text counts."""
    own = str(segment_id) if segment_id is not None else f"{name}\0{content}"
    return sha256(f"{knowledge_base_id}\0{own}".encode()).hexdigest()[:REF_LENGTH]


def split_unfinished(text: str) -> tuple[str, str]:
    """`text` without the end that may be the start of a marker, and that end."""
    tail = text[-MAX_MARKER_CHARS:]
    found = _UNFINISHED.search(tail)
    cut = len(text) - len(tail) + (found.start() if found else len(tail))
    return text[:cut], text[cut:]


def replace_markers(text: str, write: Callable[[list[str], int], str]) -> str:
    """`text` with each marker replaced by `write(ids, offset)`, where `offset` is its place in the new text.

    The spaces before a marker stay only when `write` returns something.
    """
    parts: list[str] = []
    length, end = 0, 0
    for match in _MARKER.finditer(text):
        before = text[end : match.start()]
        marker = match.group()
        space = marker[: len(marker) - len(marker.lstrip(" \t"))]
        written = write([ref.lower() for ref in _refs(marker)], length + len(before) + len(space))
        piece = before + (space + written if written else "")
        parts.append(piece)
        length += len(piece)
        end = match.end()
    parts.append(text[end:])
    return "".join(parts)


def _refs(marker: str) -> list[str]:
    return _REF.findall(re.sub(r"src:", " ", marker, flags=re.IGNORECASE))
