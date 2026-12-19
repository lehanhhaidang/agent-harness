"""Splitting extracted text into chunks, measured in characters.

The approach follows the structure-aware splitters used by established platforms: cut at the
largest boundary that still fits. A text is broken into units at the highest level that
leaves every unit within the size (paragraphs, then lines, then sentences, then clauses,
then words, then characters), units keep their trailing separator so nothing is lost, and
consecutive units are merged greedily into chunks of at most `max_chars` characters. With an
overlap, a new chunk starts with the last `overlap_chars` characters of the previous one.

Sentence and clause ends cover the languages in scope: Latin punctuation followed by a space
(English, Vietnamese) and CJK punctuation, which needs no space (Chinese, Japanese).

Continuous prose formats (`pdf`, `txt`, `md`, `docx`, `html`) join consecutive sections across
page breaks when `continuous=True` while mapping each chunk's starting offset back to its page
number; record-based formats (`csv`, `xlsx`) pass `continuous=False` so rows remain isolated
boundaries. Parent-child mode embeds the small children and returns the parent (a paragraph-sized
chunk, or the whole document) as context.

Invariants:
- Every chunk is non-empty, stripped, and at most `max_chars` long (children at most
  `child_max_chars`); positions start at 1 and have no gaps.
- Joining a section's chunks without overlap reproduces its text up to the whitespace at cuts.
- With an overlap, a chunk starts with the end of the previous chunk (cut at a word in spaced
  scripts), only when both still fit in `max_chars`.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

_LEVELS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\n{2,}"),
    re.compile(r"\n"),
    re.compile(r"(?<=[.!?])[ ]+|(?<=[。！？；…])"),
    re.compile(r"(?<=[,;:])[ ]+|(?<=[，、；：])"),
    re.compile(r"[ ]+"),
)
_TERMINAL_PUNCTUATION = frozenset(".!?:;\"'”’)]。！？；：」』】）…")
_CJK_CHAR = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")
_BLOCK_START = re.compile(r"^(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>\s|\|)")


@dataclass(frozen=True, slots=True)
class Section:
    """A piece of extracted text that chunks never cross."""

    text: str
    page: int | None = None
    """1-based page for paged formats; None otherwise."""


@dataclass(frozen=True, slots=True)
class Chunk:
    position: int
    content: str
    page: int | None


@dataclass(frozen=True, slots=True)
class ParentChunk:
    position: int
    content: str
    page: int | None
    children: tuple[str, ...]
    """Child chunk texts in order; the parts that are embedded and searched."""


def split_text(text: str, max_chars: int, overlap_chars: int = 0) -> list[str]:
    """Chunks of `text`, each at most `max_chars` characters. Requires 0 <= overlap < max."""
    if max_chars < 1 or not 0 <= overlap_chars < max_chars:
        raise ValueError("need max_chars >= 1 and 0 <= overlap_chars < max_chars")
    units = list(_units(text, max_chars, 0))
    return [chunk for chunk in (c.strip() for c in _merge(units, max_chars, overlap_chars)) if chunk]


def general_chunks(
    sections: Sequence[Section], max_chars: int, overlap_chars: int, *, continuous: bool = False
) -> list[Chunk]:
    if continuous and len(sections) > 1:
        joined, spans = _join_sections(sections)
        if not joined:
            return []
        return [
            Chunk(position=pos, content=content, page=_page_at(offset, spans))
            for pos, (offset, content) in enumerate(_split_with_offsets(joined, max_chars, overlap_chars), start=1)
        ]
    chunks: list[Chunk] = []
    for section in sections:
        for content in split_text(section.text, max_chars, overlap_chars):
            chunks.append(Chunk(position=len(chunks) + 1, content=content, page=section.page))
    return chunks


def paragraph_parent_chunks(
    sections: Sequence[Section], parent_max_chars: int, child_max_chars: int, *, continuous: bool = False
) -> list[ParentChunk]:
    if continuous and len(sections) > 1:
        joined, spans = _join_sections(sections)
        if not joined:
            return []
        return [
            ParentChunk(
                position=pos,
                content=content,
                page=_page_at(offset, spans),
                children=tuple(split_text(content, child_max_chars)),
            )
            for pos, (offset, content) in enumerate(_split_with_offsets(joined, parent_max_chars), start=1)
        ]
    parents: list[ParentChunk] = []
    for section in sections:
        for content in split_text(section.text, parent_max_chars):
            children = tuple(split_text(content, child_max_chars))
            parents.append(ParentChunk(len(parents) + 1, content, section.page, children))
    return parents


def full_document_parent_chunk(
    sections: Sequence[Section], child_max_chars: int, *, continuous: bool = False
) -> list[ParentChunk]:
    """One parent holding the whole document; children span pages when `continuous` is True."""
    if continuous and len(sections) > 1:
        content, _ = _join_sections(sections)
        if not content:
            return []
        children = tuple(split_text(content, child_max_chars))
        page = next((s.page for s in sections if s.text.strip()), None)
        return [ParentChunk(position=1, content=content, page=page, children=children)]
    content = "\n\n".join(s.text.strip() for s in sections if s.text.strip())
    if not content:
        return []
    children = tuple(child for s in sections for child in split_text(s.text, child_max_chars))
    page = sections[0].page if sections else None
    return [ParentChunk(position=1, content=content, page=page, children=children)]


def _units(text: str, max_chars: int, level: int) -> Iterator[str]:
    """Pieces of `text` (separators kept at their ends), each at most `max_chars` long."""
    if len(text.rstrip()) <= max_chars:
        yield text
        return
    for depth in range(level, len(_LEVELS)):
        pieces = _cut(text, _LEVELS[depth])
        if len(pieces) > 1:
            for piece in pieces:
                yield from _units(piece, max_chars, depth + 1)
            return
    for start in range(0, len(text), max_chars):
        yield text[start : start + max_chars]


def _cut(text: str, boundary: re.Pattern[str]) -> list[str]:
    """Split after each match, keeping the matched separator on the left piece."""
    pieces: list[str] = []
    start = 0
    for match in boundary.finditer(text):
        end = match.end()
        if end > start and end < len(text):
            pieces.append(text[start:end])
            start = end
    pieces.append(text[start:])
    return [p for p in pieces if p]


def _merge(units: Sequence[str], max_chars: int, overlap_chars: int) -> Iterator[str]:
    """Greedy merge; trailing whitespace never counts toward the size, since chunks are stripped."""
    current = ""
    for unit in units:
        if current.strip() and len((current + unit).rstrip()) > max_chars:
            yield current
            current = _overlap(current, overlap_chars, unit, max_chars)
        current += unit
    if current.strip():
        yield current


def _overlap(previous: str, overlap_chars: int, unit: str, max_chars: int) -> str:
    """The end of `previous` (at most `overlap_chars`, starting at a word) to repeat before `unit`, if it fits."""
    body = previous.rstrip()
    if overlap_chars <= 0 or not body:
        return ""
    tail = body[-overlap_chars:]
    cut_inside_word = len(body) > overlap_chars and not body[-overlap_chars - 1].isspace()
    if cut_inside_word and " " in tail:
        tail = tail[tail.index(" ") + 1 :]
    tail = tail.lstrip() + previous[len(body) :]
    return tail if len((tail + unit).rstrip()) <= max_chars else ""


def _split_with_offsets(text: str, max_chars: int, overlap_chars: int = 0) -> list[tuple[int, str]]:
    """Like `split_text`, paired with each chunk's starting character offset in `text`."""
    if max_chars < 1 or not 0 <= overlap_chars < max_chars:
        raise ValueError("need max_chars >= 1 and 0 <= overlap_chars < max_chars")
    units = list(_units(text, max_chars, 0))
    result: list[tuple[int, str]] = []
    current = ""
    current_start = 0
    cursor = 0
    for unit in units:
        if current.strip() and len((current + unit).rstrip()) > max_chars:
            stripped = current.strip()
            leading = len(current) - len(current.lstrip())
            result.append((current_start + leading, stripped))
            overlap = _overlap(current, overlap_chars, unit, max_chars)
            current_start = cursor - len(overlap)
            current = overlap
        if not current:
            current_start = cursor
        current += unit
        cursor += len(unit)
    if current.strip():
        leading = len(current) - len(current.lstrip())
        result.append((current_start + leading, current.strip()))
    return result


def _join_sections(sections: Sequence[Section]) -> tuple[str, list[tuple[int, int | None]]]:
    """Join consecutive prose sections, preserving each section's start offset and page number."""
    parts: list[str] = []
    spans: list[tuple[int, int | None]] = []
    offset = 0
    previous_text = ""
    for section in sections:
        body = section.text.strip()
        if not body:
            continue
        if parts:
            separator = _section_separator(previous_text, body)
            parts.append(separator)
            offset += len(separator)
        spans.append((offset, section.page))
        parts.append(body)
        offset += len(body)
        previous_text = body
    return "".join(parts), spans


def _section_separator(previous: str, following: str) -> str:
    """Keep mid-sentence page breaks whole; separate paragraphs and headings with a blank line."""
    if _BLOCK_START.match(following):
        return "\n\n"
    last_char = previous[-1]
    first_char = following[0]
    if last_char in _TERMINAL_PUNCTUATION:
        return "\n\n"
    if _CJK_CHAR.match(last_char) and _CJK_CHAR.match(first_char):
        return ""
    if first_char.islower():
        return " "
    return "\n\n"


def _page_at(offset: int, spans: Sequence[tuple[int, int | None]]) -> int | None:
    if not spans:
        return None
    starts = [start for start, _ in spans]
    index = max(0, bisect_right(starts, max(0, offset)) - 1)
    return spans[index][1]
