"""Upload checks and storing files per workspace, on a real directory."""

import io
import zipfile
from pathlib import Path
from uuid import UUID

import pytest

from adapters.storage.local_file_store import LocalFileStore
from adapters.storage.upload_limits import DefaultUploadLimits
from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.files.checks import check_upload, content_matches, extension_of
from services.files.contracts import (
    DEFAULT_MAX_FILE_BYTES,
    SUPPORTED_EXTENSIONS,
    EmptyFileError,
    FileContentMismatchError,
    FileKey,
    FileTooLargeError,
    FileTypeNotAllowedError,
    StoredFileMissingError,
    Upload,
    UploadLimits,
)
from services.files.service import FileService

LIMITS = UploadLimits(max_file_bytes=1024, allowed_extensions=SUPPORTED_EXTENSIONS)
WORKSPACE = WorkspaceId(UUID("00000000-0000-7000-8000-000000000001"))
OTHER_WORKSPACE = WorkspaceId(UUID("00000000-0000-7000-8000-000000000002"))
FILE_ID = UUID("00000000-0000-7000-8000-0000000000aa")


def office_file(part: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(part, "<root/>")
    return buffer.getvalue()


def admin(workspace: WorkspaceId = WORKSPACE) -> AdminCaller:
    return AdminCaller(account_id=AccountId(UUID(int=1)), workspace_id=workspace, role=WorkspaceRole.ADMIN)


# ---------- checks ----------


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("notes.txt", "Xin chào, thế giới".encode()),
        ("README.MD", b"# Title\n"),
        ("page.html", b"<h1>Hi</h1>"),
        ("rows.csv", b"a,b\n1,2\n"),
        ("utf16.txt", "Tiếng Việt".encode("utf-16")),
        ("report.pdf", b"%PDF-1.7\n..."),
        ("report.pdf", b"\n\n  %PDF-1.4 after a little leading junk"),
        ("letter.docx", office_file("word/document.xml")),
        ("sheet.xlsx", office_file("xl/workbook.xml")),
    ],
)
def test_genuine_files_pass(filename: str, data: bytes) -> None:
    assert check_upload(filename, data, LIMITS) == extension_of(filename)


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("report.pdf", b"MZ\x90\x00 an executable"),
        ("letter.docx", office_file("xl/workbook.xml")),
        ("sheet.xlsx", b"PK\x03\x04 not really a zip"),
        ("notes.txt", b"\x7fELF\x02\x01\x01\x00\x00binary"),
    ],
)
def test_renamed_files_are_refused(filename: str, data: bytes) -> None:
    with pytest.raises(FileContentMismatchError):
        check_upload(filename, data, LIMITS)


@pytest.mark.parametrize("filename", ["script.exe", "archive.zip", "noextension", "photo.png"])
def test_unlisted_types_are_refused(filename: str) -> None:
    with pytest.raises(FileTypeNotAllowedError):
        check_upload(filename, b"data", LIMITS)


def test_a_workspace_can_narrow_the_types() -> None:
    narrow = UploadLimits(max_file_bytes=1024, allowed_extensions=frozenset({"pdf"}))

    with pytest.raises(FileTypeNotAllowedError):
        check_upload("notes.txt", b"text", narrow)


def test_size_limit_and_empty_files() -> None:
    assert check_upload("a.txt", b"x" * 1024, LIMITS) == "txt"
    with pytest.raises(FileTooLargeError):
        check_upload("a.txt", b"x" * 1025, LIMITS)
    with pytest.raises(EmptyFileError):
        check_upload("a.txt", b"", LIMITS)


def test_unknown_extensions_never_match_content() -> None:
    assert not content_matches("exe", b"anything")


def test_limits_are_clipped_to_the_operator_ceiling() -> None:
    assert DefaultUploadLimits(ceiling_bytes=1000).for_workspace(WORKSPACE).max_file_bytes == 1000
    default = DefaultUploadLimits(ceiling_bytes=10**9).for_workspace(WORKSPACE)
    assert default.max_file_bytes == DEFAULT_MAX_FILE_BYTES


# ---------- local store ----------


@pytest.mark.parametrize(
    "key",
    ["", "/etc/passwd", "../outside.txt", "files/../../outside.txt", "files\\..\\x", "C:/x", "files/a/../../../x"],
)
def test_keys_that_escape_the_root_are_refused(tmp_path: Path, key: str) -> None:
    store = LocalFileStore(tmp_path / "files")

    with pytest.raises(ValueError, match="escapes"):
        store.save(FileKey(key), b"x")
    with pytest.raises(ValueError, match="escapes"):
        store.delete(FileKey(key))


def test_save_load_stream_and_idempotent_delete(tmp_path: Path) -> None:
    store = LocalFileStore(tmp_path)
    key = FileKey("files/w/a.txt")
    data = b"x" * 200_000

    store.save(key, data)

    assert store.exists(key)
    assert store.load(key) == data
    assert b"".join(store.load_stream(key)) == data
    assert not [p for p in (tmp_path / "files/w").iterdir() if p.name.startswith(".upload-")]
    store.delete(key)
    store.delete(key)
    assert not store.exists(key)
    with pytest.raises(StoredFileMissingError):
        store.load(key)
    with pytest.raises(StoredFileMissingError):
        store.load_stream(key)


# ---------- service ----------


def test_uploads_are_stored_under_a_generated_key_in_the_workspace(tmp_path: Path) -> None:
    store = LocalFileStore(tmp_path)
    service = FileService(store=store, limits=DefaultUploadLimits(10**9), new_id=lambda: FILE_ID)

    stored = service.store_upload(admin(), Upload(filename="../../Báo cáo.PDF", data=b"%PDF-1.7 body"))

    assert stored.key == f"files/{WORKSPACE}/{FILE_ID}.pdf"
    assert (stored.filename, stored.extension, stored.size_bytes) == ("../../Báo cáo.PDF", "pdf", 13)
    assert store.load(stored.key) == b"%PDF-1.7 body"


def test_workspaces_get_separate_keys(tmp_path: Path) -> None:
    service = FileService(store=LocalFileStore(tmp_path), limits=DefaultUploadLimits(10**9), new_id=lambda: FILE_ID)

    first = service.store_upload(admin(WORKSPACE), Upload("a.txt", b"one"))
    second = service.store_upload(admin(OTHER_WORKSPACE), Upload("a.txt", b"two"))

    assert first.key != second.key
    assert first.key.startswith(f"files/{WORKSPACE}/")
    assert second.key.startswith(f"files/{OTHER_WORKSPACE}/")


def test_a_refused_upload_writes_nothing(tmp_path: Path) -> None:
    service = FileService(store=LocalFileStore(tmp_path), limits=DefaultUploadLimits(10**9), new_id=lambda: FILE_ID)

    with pytest.raises(FileContentMismatchError):
        service.store_upload(admin(), Upload("evil.pdf", b"MZ not a pdf"))

    assert not any(tmp_path.rglob("*.*"))
