"""Upload checks: size, extension, and whether the content matches the extension.

Pure functions; nothing here reads or writes storage. The content check is a guard, not
a parser: it stops a renamed file (an executable called `report.pdf`) from reaching a
reader, and leaves real validation to the reader.
"""

import io
import zipfile
from pathlib import PurePath

from services.files.contracts import (
    EmptyFileError,
    FileContentMismatchError,
    FileTooLargeError,
    FileTypeNotAllowedError,
    UploadLimits,
)

PDF_SIGNATURE = b"%PDF-"
PDF_SIGNATURE_WINDOW = 1024
"""Readers accept the signature anywhere in the first kilobyte."""

TEXT_SAMPLE_BYTES = 8192

_ZIP_PARTS = {
    "docx": "word/document.xml",
    "xlsx": "xl/workbook.xml",
}
_TEXT_EXTENSIONS = frozenset({"txt", "md", "html", "csv"})


def extension_of(filename: str) -> str:
    """Lower-case extension without the dot; empty when there is none."""
    return PurePath(filename).suffix.removeprefix(".").lower()


def check_upload(filename: str, data: bytes, limits: UploadLimits) -> str:
    """Return the file's extension when the upload passes every check.

    Raises `EmptyFileError`, `FileTooLargeError`, `FileTypeNotAllowedError`, or
    `FileContentMismatchError`, in that order of precedence.
    """
    if not data:
        raise EmptyFileError
    if len(data) > limits.max_file_bytes:
        raise FileTooLargeError(limits.max_file_bytes)
    extension = extension_of(filename)
    if extension not in limits.allowed_extensions:
        raise FileTypeNotAllowedError(extension, limits.allowed_extensions)
    if not content_matches(extension, data):
        raise FileContentMismatchError(extension)
    return extension


def content_matches(extension: str, data: bytes) -> bool:
    """Whether `data` looks like a file of this extension. Unknown extensions never match."""
    if extension == "pdf":
        return PDF_SIGNATURE in data[:PDF_SIGNATURE_WINDOW]
    if extension in _ZIP_PARTS:
        return _zip_contains(data, _ZIP_PARTS[extension])
    if extension in _TEXT_EXTENSIONS:
        return _looks_like_text(data)
    return False


def _zip_contains(data: bytes, part: str) -> bool:
    """Reads only the ZIP directory; nothing is decompressed, so a ZIP bomb costs nothing here."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return part in archive.namelist()
    except zipfile.BadZipFile:
        return False


def _looks_like_text(data: bytes) -> bool:
    """No NUL byte in the first 8 KB, unless the text is UTF-16 (which has a byte order mark)."""
    sample = data[:TEXT_SAMPLE_BYTES]
    if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True
    return b"\x00" not in sample
