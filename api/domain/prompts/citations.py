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

_REF = re.compile(rf"[0-9a-f]{{{REF_LENGTH}}}")
_IDS = r"[0-9a-z_\-\s,;:]"
"""What stands between the brackets: wrong ids too, because models miscopy them and readers must see none."""
_MARKER = re.compile(rf"[ \t]*[\[【]\s*src:{_IDS}{{0,{MAX_MARKER_CHARS}}}[\]】]", re.IGNORECASE)
_UNFINISHED = re.compile(rf"[ \t]*(?:[\[【]\s*(?:s|sr|src|src:{_IDS}*)?)?\Z", re.IGNORECASE)
_NEVER_FINISHED = re.compile(rf"[ \t]*[\[【]\s*src(?::{_IDS}*)?\Z", re.IGNORECASE)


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


def without_unfinished_marker(text: str) -> str:
    """`text` without the marker it breaks off in, for when nothing more comes."""
    return _NEVER_FINISHED.sub("", text)


def replace_markers(text: str, write: Callable[[list[str], int], str]) -> str:
    """`text` with each marker replaced by `write(ids, offset)`, where `offset` is its place in the new text.

    `ids` holds only what has the form of an id, so it is empty for a marker with nothing but miscopied ones.

    The spaces before a marker stay only when `write` returns something.
    """
    parts: list[str] = []
    length, end = 0, 0
    for match in _MARKER.finditer(text):
        before = text[end : match.start()]
        marker = match.group()
        space = marker[: len(marker) - len(marker.lstrip(" \t"))]
        written = write(_refs(marker), length + len(before) + len(space))
        piece = before + (space + written if written else "")
        parts.append(piece)
        length += len(piece)
        end = match.end()
    parts.append(text[end:])
    return "".join(parts)


def _refs(marker: str) -> list[str]:
    words = re.split(r"[^0-9a-z_\-]+", re.sub(r"src:", " ", marker.lower()))
    return [word for word in words if _REF.fullmatch(word)]
