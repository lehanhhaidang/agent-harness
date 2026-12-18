"""From extracted sections to chunks: normalize, warn about legacy fonts, and split per the knowledge base's settings.

Pure; the indexing use case (P1 step 4b) stores and embeds what this returns.
"""

import re
from collections import Counter
from dataclasses import dataclass

from domain.ingestion.chunking import (
    Chunk,
    ParentChunk,
    Section,
    full_document_parent_chunk,
    general_chunks,
    paragraph_parent_chunks,
)
from domain.ingestion.legacy_encoding import looks_like_legacy_vietnamese
from domain.ingestion.text import normalize_text
from enums.knowledge import ParentMode
from services.ingestion.contracts import ExtractedDocument, ReadError, ReadFailure, ReadWarning
from services.knowledge.contracts import ChunkSettings, GeneralChunking

MIN_PAGES_FOR_MARGIN_STRIP = 5
MARGIN_FREQUENCY_THRESHOLD = 0.6
MAX_MARGIN_LINE_CHARS = 120
_DIGITS = re.compile(r"\d+")
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class PreparedDocument:
    chunks: tuple[Chunk, ...] | tuple[ParentChunk, ...]
    """`Chunk`s in general mode, `ParentChunk`s in parent-child mode."""
    warnings: tuple[ReadWarning, ...]
    char_count: int


def prepare(extracted: ExtractedDocument, settings: ChunkSettings) -> PreparedDocument:
    """Raises `ReadError(NO_TEXT)` when nothing is left after normalization."""
    sections = [Section(normalize_text(s.text), s.page) for s in extracted.sections]
    sections = [s for s in sections if s.text]
    if not sections:
        raise ReadError(ReadFailure.NO_TEXT)
    if extracted.continuous:
        sections = _strip_running_margins(sections)
    warnings = list(extracted.warnings)
    if looks_like_legacy_vietnamese("\n".join(s.text for s in sections)):
        warnings.append(ReadWarning.LEGACY_VIETNAMESE_FONT)
    return PreparedDocument(
        chunks=_chunks(sections, settings, continuous=extracted.continuous),
        warnings=tuple(dict.fromkeys(warnings)),
        char_count=sum(len(s.text) for s in sections),
    )


def _chunks(
    sections: list[Section], settings: ChunkSettings, *, continuous: bool
) -> tuple[Chunk, ...] | tuple[ParentChunk, ...]:
    if isinstance(settings, GeneralChunking):
        return tuple(general_chunks(sections, settings.max_chars, settings.overlap_chars, continuous=continuous))
    if settings.parent_mode is ParentMode.FULL_DOCUMENT:
        return tuple(full_document_parent_chunk(sections, settings.child_max_chars, continuous=continuous))
    return tuple(
        paragraph_parent_chunks(sections, settings.parent_max_chars, settings.child_max_chars, continuous=continuous)
    )


def _strip_running_margins(sections: list[Section]) -> list[Section]:
    """Remove repeated page headers/footers/page numbers on multi-page prose documents (spec P1-later-01)."""
    if len(sections) < MIN_PAGES_FOR_MARGIN_STRIP or any(s.page is None for s in sections):
        return sections
    lines_per_page = [s.text.splitlines() for s in sections]
    header_key = _dominant_margin_key(lines_per_page, index=0)
    footer_key = _dominant_margin_key(lines_per_page, index=-1)
    if not header_key and not footer_key:
        return sections
    cleaned: list[Section] = []
    for section, lines in zip(sections, lines_per_page, strict=True):
        trimmed = list(lines)
        if header_key and len(trimmed) > 1 and _margin_key(trimmed[0]) == header_key:
            trimmed.pop(0)
        if footer_key and len(trimmed) > 1 and _margin_key(trimmed[-1]) == footer_key:
            trimmed.pop()
        text = "\n".join(trimmed).strip()
        cleaned.append(Section(text or section.text, section.page))
    return cleaned


def _dominant_margin_key(pages: list[list[str]], *, index: int) -> str | None:
    counts = Counter(_margin_key(lines[index]) for lines in pages if lines)
    counts.pop("", None)
    if not counts:
        return None
    key, frequency = counts.most_common(1)[0]
    return key if frequency / len(pages) >= MARGIN_FREQUENCY_THRESHOLD else None


def _margin_key(line: str) -> str:
    stripped = line.strip()
    if not stripped or len(stripped) > MAX_MARGIN_LINE_CHARS:
        return ""
    return _SPACES.sub(" ", _DIGITS.sub("#", stripped)).lower()
