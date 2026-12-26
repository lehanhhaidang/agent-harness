"""Upload checks: size, extension, and whether the content matches the extension.

Pure functions; nothing here reads or writes storage. The content check is a guard, not
a parser: it stops a renamed file (an executable called `report.pdf`) from reaching a
reader, and leaves real validation to the reader. DOCX and XLSX are ZIP archives, so what they unpack
to is limited too: a small file could otherwise fill the memory of the process that reads it.
"""

import io
import lzma
import zipfile
import zlib
from pathlib import PurePath

from services.files.contracts import (
    EmptyFileError,
    FileContentMismatchError,
    FileTooLargeError,
    FileTypeNotAllowedError,
    FileUnpacksTooLargeError,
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
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
"""All parts of an Office file together, pictures included."""
MAX_TEXT_BYTES = {"docx": 20 * 1024 * 1024, "xlsx": 50 * 1024 * 1024}
"""The XML parts only. Reading costs up to 16 times this in memory (DOCX) and a second for each megabyte."""
MAX_PARTS = 10_000
_SAMPLE_BYTES = 64
_BEFORE_XML = b"\xef\xbb\xbf\xff\xfe \t\r\n\x00"
"""Byte order marks, spaces, and the zero bytes of UTF-16: what may come before the first `<`."""
_TEXT_EXTENSIONS = frozenset({"txt", "md", "html", "csv"})


def extension_of(filename: str) -> str:
    """Lower-case extension without the dot; empty when there is none."""
    return PurePath(filename).suffix.removeprefix(".").lower()


def check_upload(filename: str, data: bytes, limits: UploadLimits) -> str:
    """Return the file's extension when the upload passes every check.

    Raises `EmptyFileError`, `FileTooLargeError`, `FileTypeNotAllowedError`,
    `FileContentMismatchError`, or `FileUnpacksTooLargeError`, in that order of precedence.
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
    check_unpacked_size(extension, data)
    return extension


def check_unpacked_size(extension: str, data: bytes) -> None:
    """Raises `FileUnpacksTooLargeError` for a DOCX or XLSX that holds more than the limits above.

    Reads the ZIP directory and the first bytes of each part. The stated sizes can be trusted: `zipfile` never
    returns more than them. A file that is no ZIP archive passes; its reader reports it.
    """
    if extension not in MAX_TEXT_BYTES:
        return
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            total = sum(part.file_size for part in parts)
            if len(parts) > MAX_PARTS or total > MAX_UNPACKED_BYTES:
                raise FileUnpacksTooLargeError
            allowed = MAX_TEXT_BYTES[extension]
            if total > allowed and sum(p.file_size for p in parts if _may_be_xml(archive, p)) > allowed:
                raise FileUnpacksTooLargeError
    except zipfile.BadZipFile:
        return


def _may_be_xml(archive: zipfile.ZipFile, part: zipfile.ZipInfo) -> bool:
    """By content: Office readers find the document through its declared type, whatever the part is called."""
    try:
        with archive.open(part) as content:
            start = content.read(_SAMPLE_BYTES).lstrip(_BEFORE_XML)
    except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, NotImplementedError, RuntimeError, EOFError, OSError):
        return True
    return not start or start.startswith(b"<")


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
