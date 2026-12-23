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
number. The joined text is cut at every heading (`domain.ingestion.headings`), and each chunk
carries the path of its section, such as "Chapter 1 > Leave". Record-based formats (`csv`, `xlsx`)
pass `continuous=False` so rows remain isolated boundaries. Parent-child mode embeds the small
children and returns the parent (a section or a part of it, or the whole document) as context.

A Markdown table that does not fit is cut between rows, and each later piece repeats its header; a
code fence stays whole when it fits and is cut at lines otherwise.

Invariants:
- Every chunk is non-empty, stripped, and at most `max_chars` long (children at most
  `child_max_chars`); positions start at 1 and have no gaps.
- A chunk never holds text of two sections, and an overlap never crosses a heading.
- Joining a section's chunks without overlap reproduces its text up to the whitespace at cuts and
  the repeated table headers. A heading directly followed by a deeper one makes no chunk of its own:
  it is in the path of every section below it.
- With an overlap, a chunk starts with the end of the previous chunk (cut at a word in spaced
  scripts), only when both still fit in `max_chars`.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from domain.ingestion.headings import MAX_HEADING_CHARS, Heading, fenced_spans, find_headings, starts_with_section_word

MAX_HEADING_PATH_CHARS = 200
PATH_SEPARATOR = " > "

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
_TABLE = re.compile(r"^\|[^\n]*\n\|?[ ]*:?-[-:| ]*(?:\n\|[^\n]*)*(?:\n|$)", re.MULTILINE)
"""A Markdown table: its header, the `---` line, and its rows."""
_BLANK_LINES = re.compile(r"\n*")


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
    heading: str = ""
    """Path of the section, outermost first, at most `MAX_HEADING_PATH_CHARS`; empty outside any section."""


@dataclass(frozen=True, slots=True)
class ChildChunk:
    content: str
    heading: str = ""


@dataclass(frozen=True, slots=True)
class ParentChunk:
    position: int
    content: str
    page: int | None
    children: tuple[ChildChunk, ...]
    """In order; the parts that are embedded and searched."""
    heading: str = ""
    """Empty for a parent that holds the whole document; its children have their own."""


@dataclass(frozen=True, slots=True)
class _Unit:
    """A piece that is never cut again."""

    text: str
    size: int
    """Characters of the source it covers; less than its length when it repeats a table header."""
    table: bool = False
    """A piece of a table that was cut; no overlap goes next to it."""


@dataclass(frozen=True, slots=True)
class _Span:
    start: int
    end: int
    heading: str
    title: str = ""
    """The heading as written, when the path keeps all of it; empty otherwise."""


def split_text(text: str, max_chars: int, overlap_chars: int = 0) -> list[str]:
    """Chunks of `text`, each at most `max_chars` characters. Requires 0 <= overlap < max."""
    if max_chars < 1 or not 0 <= overlap_chars < max_chars:
        raise ValueError("need max_chars >= 1 and 0 <= overlap_chars < max_chars")
    return [content for _, content in _split_with_offsets(text, max_chars, overlap_chars)]


def general_chunks(
    sections: Sequence[Section], max_chars: int, overlap_chars: int, *, continuous: bool = False
) -> list[Chunk]:
    chunks: list[Chunk] = []
    if continuous:
        joined, pages = _join_sections(sections)
        for span in _spans(joined):
            for offset, content in _split_span(joined, span, max_chars, overlap_chars):
                page = _page_at(span.start + offset, pages)
                chunks.append(Chunk(len(chunks) + 1, content, page, span.heading))
        return chunks
    for section in sections:
        for content in split_text(section.text, max_chars, overlap_chars):
            chunks.append(Chunk(position=len(chunks) + 1, content=content, page=section.page))
    return chunks


def paragraph_parent_chunks(
    sections: Sequence[Section], parent_max_chars: int, child_max_chars: int, *, continuous: bool = False
) -> list[ParentChunk]:
    """Each parent is one section, or a part of one that is longer than `parent_max_chars`."""
    parents = general_chunks(sections, parent_max_chars, 0, continuous=continuous)
    return [
        ParentChunk(
            position=parent.position,
            content=parent.content,
            page=parent.page,
            children=tuple(ChildChunk(c, parent.heading) for c in split_text(parent.content, child_max_chars)),
            heading=parent.heading,
        )
        for parent in parents
    ]


def full_document_parent_chunk(
    sections: Sequence[Section], child_max_chars: int, *, continuous: bool = False
) -> list[ParentChunk]:
    """One parent holding the whole document; children span pages when `continuous` is True."""
    if continuous:
        content, _ = _join_sections(sections)
        children = tuple(
            ChildChunk(child, span.heading)
            for span in _spans(content)
            for _, child in _split_span(content, span, child_max_chars, 0)
        )
    else:
        content = "\n\n".join(s.text.strip() for s in sections if s.text.strip())
        children = tuple(ChildChunk(child) for s in sections for child in split_text(s.text, child_max_chars))
    if not content:
        return []
    page = next((s.page for s in sections if s.text.strip()), None)
    return [ParentChunk(position=1, content=content, page=page, children=children)]


# ---------- sections ----------


def _spans(text: str) -> Iterator[_Span]:
    """The text cut at its headings, each span with its heading path; one span when it has none."""
    headings = find_headings(text)
    first = headings[0].offset if headings else len(text)
    if first > 0:
        yield _Span(0, first, "")
    path: list[Heading] = []
    for index, heading in enumerate(headings):
        path = [above for above in path if above.level < heading.level]
        path.append(heading)
        following = headings[index + 1] if index + 1 < len(headings) else None
        end = following.offset if following else len(text)
        title = text[heading.offset : heading.end].strip()
        title = title if len(title) <= MAX_HEADING_CHARS else ""
        if title and following and following.level > heading.level and not text[heading.end : end].strip():
            continue
        yield _Span(heading.offset, end, _path_text(path), title)


def _split_span(text: str, span: _Span, max_chars: int, overlap_chars: int) -> list[tuple[int, str]]:
    """The chunks of one section. A first chunk with only its heading is dropped: the others carry it in their path."""
    chunks = _split_with_offsets(text[span.start : span.end], max_chars, overlap_chars)
    if len(chunks) > 1 and chunks[0][1] == span.title:
        return chunks[1:]
    return chunks


def _path_text(path: Sequence[Heading]) -> str:
    """The path joined, without its outermost parts when it is too long; the nearest heading always fits."""
    names = [heading.text for heading in path]
    while len(PATH_SEPARATOR.join(names)) > MAX_HEADING_PATH_CHARS:
        names.pop(0)
    return PATH_SEPARATOR.join(names)


# ---------- units ----------


def _units(text: str, max_chars: int) -> Iterator[_Unit]:
    """Pieces of `text` in order, each at most `max_chars` long; tables and code fences are kept whole if they fit."""
    if len(text.rstrip()) <= max_chars:
        yield _Unit(text, len(text))
        return
    cursor = 0
    for start, end, is_table in _blocks(text):
        yield from _prose_units(text[cursor:start], max_chars, 0)
        block = text[start:end]
        if len(block.rstrip()) <= max_chars:
            yield _Unit(block, len(block))
        elif is_table:
            yield from _table_units(block, max_chars)
        else:
            yield from _prose_units(block, max_chars, 1)
        cursor = end
    yield from _prose_units(text[cursor:], max_chars, 0)


def _blocks(text: str) -> list[tuple[int, int, bool]]:
    """Start, end, and whether it is a table, for each table and closed code fence, with the blank lines after it."""
    fences = fenced_spans(text)
    blocks = [(start, end, False) for start, end in fences]
    for match in _TABLE.finditer(text):
        if not any(start <= match.start() < end for start, end in fences):
            blocks.append((match.start(), match.end(), True))
    return [(start, _end_of_blank_lines(text, end), is_table) for start, end, is_table in sorted(blocks)]


def _end_of_blank_lines(text: str, offset: int) -> int:
    match = _BLANK_LINES.match(text, offset)
    return match.end() if match else offset


def _table_units(table: str, max_chars: int) -> Iterator[_Unit]:
    """The table cut between rows, each piece starting with its header.

    A row that does not fit under the header is cut like prose, without it.
    """
    lines = _cut(table, _LEVELS[1])
    header, rows = "".join(lines[:2]), lines[2:]
    if len(header.rstrip()) >= max_chars:
        yield from _prose_units(table, max_chars, 1)
        return
    piece, size = header, len(header)
    for row in rows:
        if len((header + row).rstrip()) > max_chars:
            if size:
                yield _Unit(piece, size, table=True)
            yield from _prose_units(row, max_chars, 1)
            piece, size = header, 0
            continue
        if len((piece + row).rstrip()) > max_chars:
            yield _Unit(piece, size, table=True)
            piece, size = header, 0
        piece += row
        size += len(row)
    if size:
        yield _Unit(piece, size, table=True)


def _prose_units(text: str, max_chars: int, level: int) -> Iterator[_Unit]:
    """Pieces of `text` (separators kept at their ends), cut at the largest boundary from `level` on."""
    if not text:
        return
    if level == 0:
        for paragraph in _cut(text, _LEVELS[0]):
            yield from _prose_units(paragraph, max_chars, 1)
        return
    if len(text.rstrip()) <= max_chars:
        yield _Unit(text, len(text))
        return
    for depth in range(level, len(_LEVELS)):
        pieces = _cut(text, _LEVELS[depth])
        if len(pieces) > 1:
            for piece in pieces:
                yield from _prose_units(piece, max_chars, depth + 1)
            return
    for start in range(0, len(text), max_chars):
        piece = text[start : start + max_chars]
        yield _Unit(piece, len(piece))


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
    """The chunks of `text`, each with the offset where it starts.

    Units are merged greedily; trailing whitespace never counts toward the size, since chunks are
    stripped. The offset of a piece that repeats a table header is that of its first row.
    """
    if max_chars < 1 or not 0 <= overlap_chars < max_chars:
        raise ValueError("need max_chars >= 1 and 0 <= overlap_chars < max_chars")
    result: list[tuple[int, str]] = []
    current = ""
    current_start = 0
    cursor = 0
    after_table = False
    for unit in _units(text, max_chars):
        if current.strip() and len((current + unit.text).rstrip()) > max_chars:
            result.append(_stripped(current_start, current))
            beside_table = after_table or unit.table
            current = "" if beside_table else _overlap(current, overlap_chars, unit.text, max_chars)
            current_start = cursor - len(current)
        if not current:
            current_start = cursor
        current += unit.text
        cursor += unit.size
        after_table = unit.table
    if current.strip():
        result.append(_stripped(current_start, current))
    return result


def _stripped(start: int, text: str) -> tuple[int, str]:
    return start + len(text) - len(text.lstrip()), text.strip()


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
    if _BLOCK_START.match(following) or starts_with_section_word(following):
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
