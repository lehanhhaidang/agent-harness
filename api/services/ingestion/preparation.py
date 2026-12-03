"""From extracted sections to chunks: normalize, warn about legacy fonts, and split per the knowledge base's settings.

Pure; the indexing use case (P1 step 4b) stores and embeds what this returns.
"""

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
    warnings = list(extracted.warnings)
    if looks_like_legacy_vietnamese("\n".join(s.text for s in sections)):
        warnings.append(ReadWarning.LEGACY_VIETNAMESE_FONT)
    return PreparedDocument(
        chunks=_chunks(sections, settings),
        warnings=tuple(dict.fromkeys(warnings)),
        char_count=sum(len(s.text) for s in sections),
    )


def _chunks(sections: list[Section], settings: ChunkSettings) -> tuple[Chunk, ...] | tuple[ParentChunk, ...]:
    if isinstance(settings, GeneralChunking):
        return tuple(general_chunks(sections, settings.max_chars, settings.overlap_chars))
    if settings.parent_mode is ParentMode.FULL_DOCUMENT:
        return tuple(full_document_parent_chunk(sections, settings.child_max_chars))
    return tuple(paragraph_parent_chunks(sections, settings.parent_max_chars, settings.child_max_chars))
