"""The built-in `DocumentReader`: runs in the worker and needs no other service.

Covers TXT and Markdown (encoding detected), PDF, DOCX, HTML, CSV, and XLSX. Heavier
layout analysis and OCR belong to the optional Docling and Unstructured readers.
"""

from collections.abc import Callable

from adapters.readers.documents import read_docx, read_html, read_pdf
from adapters.readers.spreadsheets import read_csv, read_xlsx
from adapters.readers.text_decoding import decode_text
from domain.ingestion.chunking import Section
from services.files.checks import check_unpacked_size
from services.files.contracts import FileUnpacksTooLargeError
from services.ingestion.contracts import ExtractedDocument, ReadError, ReadFailure

_READERS: dict[str, Callable[[bytes], list[Section]]] = {
    "txt": lambda data: [Section(text=decode_text(data))],
    "md": lambda data: [Section(text=decode_text(data))],
    "pdf": read_pdf,
    "docx": read_docx,
    "html": lambda data: read_html(decode_text(data)),
    "csv": lambda data: read_csv(decode_text(data)),
    "xlsx": read_xlsx,
}

SUPPORTED = frozenset(_READERS)
NON_CONTINUOUS_EXTENSIONS = frozenset({"csv", "xlsx"})


class BuiltinReader:
    def read(self, extension: str, data: bytes) -> ExtractedDocument:
        normalized = extension.lower()
        reader = _READERS.get(normalized)
        if reader is None:
            raise ReadError(ReadFailure.UNSUPPORTED)
        try:
            check_unpacked_size(normalized, data)
        except FileUnpacksTooLargeError as error:
            raise ReadError(ReadFailure.TOO_LARGE) from error
        sections = [s for s in reader(data) if s.text.strip()]
        if not sections:
            raise ReadError(ReadFailure.NO_TEXT)
        return ExtractedDocument(sections=tuple(sections), continuous=normalized not in NON_CONTINUOUS_EXTENSIONS)
