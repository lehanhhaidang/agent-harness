"""Records, ports, and errors of document ingestion.

A reader turns a stored file into sections of text. Headings and tables are kept as Markdown
so chunks follow the document's structure. Readers never normalize; the pipeline does.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from domain.ingestion.chunking import Section
from enums.knowledge import ReaderKind


class ReadFailure(StrEnum):
    UNSUPPORTED = "unsupported"
    """This reader does not handle the file type."""
    UNREADABLE = "unreadable"
    """The file is damaged, encrypted, or not what its extension says."""
    TOO_LARGE = "too_large"
    """A small file that unpacks to more data than the server reads."""
    NO_TEXT = "no_text"
    """The file has no text at all."""
    NO_TEXT_LAYER = "no_text_layer"
    """A PDF whose pages are images (a scan): only OCR, such as the Docling reader, can read it."""
    SERVICE_UNAVAILABLE = "service_unavailable"
    """An optional reader service did not answer, timed out, or failed; trying again may work."""


class ReadWarning(StrEnum):
    LEGACY_VIETNAMESE_FONT = "legacy_vietnamese_font"
    """The text looks like a TCVN3 or VNI font: re-save the source in Unicode."""


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    sections: tuple[Section, ...]
    warnings: tuple[ReadWarning, ...] = ()
    continuous: bool = True
    """True for prose formats (PDF, DOCX, TXT, MD, HTML) whose sections may merge across page breaks;
    False for tabular/record formats (CSV, XLSX) where each section is an independent row."""


class ReadError(Exception):
    """Reading failed. `failure` says why; `message` is safe to show to the admin."""

    MESSAGES: dict[ReadFailure, str] = {
        ReadFailure.UNSUPPORTED: "This reader does not support the file type.",
        ReadFailure.UNREADABLE: "The file could not be read. It may be damaged or password protected.",
        ReadFailure.TOO_LARGE: "The file unpacks to more data than this server reads. Split it into smaller files.",
        ReadFailure.NO_TEXT: "The file contains no text.",
        ReadFailure.NO_TEXT_LAYER: "This PDF has no text layer (it is a scan). Use the Docling reader with OCR.",
        ReadFailure.SERVICE_UNAVAILABLE: "The document reader service did not answer. Try indexing again later.",
    }

    def __init__(self, failure: ReadFailure) -> None:
        super().__init__(self.MESSAGES[failure])
        self.failure = failure
        self.message = self.MESSAGES[failure]


@dataclass(frozen=True, slots=True)
class ReaderStatus:
    kind: ReaderKind
    configured: bool
    """The operator set it up on this install."""
    reachable: bool
    """It answered just now. The built-in reader always does."""


class DocumentReader(Protocol):
    def read(self, extension: str, data: bytes) -> ExtractedDocument:
        """Sections in reading order. Raises `ReadError`; never returns an empty document."""
        ...


# ---------- indexing ----------


class IndexWarning(StrEnum):
    """Warnings the indexing step adds next to the reader's own."""

    NO_EMBEDDING_MODEL = "no_embedding_model"
    """The knowledge base has no embedding model: the document is searchable by keywords only."""
