"""Upload checks and storing files per workspace, on a real directory."""

import hashlib
import io
import zipfile
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from adapters.storage.local_file_store import LocalFileStore
from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.files import checks
from services.files.checks import check_unpacked_size, check_upload, content_matches, extension_of
from services.files.contracts import (
    DEFAULT_MAX_FILE_BYTES,
    SUPPORTED_EXTENSIONS,
    EmptyFileError,
    FileContentMismatchError,
    FileKey,
    FileTooLargeError,
    FileTypeNotAllowedError,
    FileUnpacksTooLargeError,
    InvalidUploadLimitsError,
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


class MemoryLimits:
    """`UploadLimitsStore` fake."""

    def __init__(self) -> None:
        self.saved: dict[WorkspaceId, UploadLimits] = {}

    def get(self, workspace_id: WorkspaceId) -> UploadLimits | None:
        return self.saved.get(workspace_id)

    def save(self, workspace_id: WorkspaceId, limits: UploadLimits) -> None:
        self.saved[workspace_id] = limits


def service(tmp_path: Path, ceiling: int = 10**9) -> FileService:
    return FileService(
        store=LocalFileStore(tmp_path), limits=MemoryLimits(), read_ceiling=lambda: ceiling, new_id=lambda: FILE_ID
    )


def test_defaults_are_clipped_to_the_operator_ceiling(tmp_path: Path) -> None:
    assert service(tmp_path, ceiling=1000).limits_for(admin()).max_file_bytes == 1000
    assert service(tmp_path).limits_for(admin()).max_file_bytes == DEFAULT_MAX_FILE_BYTES


def test_saved_limits_apply_per_workspace_and_are_validated(tmp_path: Path) -> None:
    files = service(tmp_path, ceiling=150 * 1024 * 1024)

    saved = files.set_limits(admin(), UploadLimits(max_file_bytes=1024, allowed_extensions=frozenset({".PDF", "txt"})))

    assert saved.allowed_extensions == frozenset({"pdf", "txt"})
    assert files.limits_for(admin()) == saved
    assert files.limits_for(admin(OTHER_WORKSPACE)).max_file_bytes == DEFAULT_MAX_FILE_BYTES
    for bad in (
        UploadLimits(max_file_bytes=151 * 1024 * 1024, allowed_extensions=frozenset({"pdf"})),
        UploadLimits(max_file_bytes=0, allowed_extensions=frozenset({"pdf"})),
        UploadLimits(max_file_bytes=1024, allowed_extensions=frozenset()),
        UploadLimits(max_file_bytes=1024, allowed_extensions=frozenset({"exe"})),
    ):
        with pytest.raises(InvalidUploadLimitsError):
            files.set_limits(admin(), bad)


def test_a_lowered_ceiling_clips_saved_limits(tmp_path: Path) -> None:
    limits = MemoryLimits()
    limits.save(WORKSPACE, UploadLimits(max_file_bytes=10**9, allowed_extensions=frozenset({"pdf"})))
    files = FileService(
        store=LocalFileStore(tmp_path), limits=limits, read_ceiling=lambda: 2048, new_id=lambda: FILE_ID
    )

    assert files.limits_for(admin()).max_file_bytes == 2048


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
    files = FileService(store=store, limits=MemoryLimits(), read_ceiling=lambda: 10**9, new_id=lambda: FILE_ID)

    stored = files.store_upload(admin(), Upload(filename="../../Báo cáo.PDF", data=b"%PDF-1.7 body"))

    assert stored.key == f"files/{WORKSPACE}/{FILE_ID}.pdf"
    assert (stored.filename, stored.extension, stored.size_bytes) == ("../../Báo cáo.PDF", "pdf", 13)
    assert stored.content_hash == hashlib.sha256(b"%PDF-1.7 body").hexdigest()
    assert store.load(stored.key) == b"%PDF-1.7 body"


def test_workspaces_get_separate_keys(tmp_path: Path) -> None:
    files = service(tmp_path)

    first = files.store_upload(admin(WORKSPACE), Upload("a.txt", b"one"))
    second = files.store_upload(admin(OTHER_WORKSPACE), Upload("a.txt", b"two"))

    assert first.key != second.key
    assert first.key.startswith(f"files/{WORKSPACE}/")
    assert second.key.startswith(f"files/{OTHER_WORKSPACE}/")


def test_a_refused_upload_writes_nothing(tmp_path: Path) -> None:
    files = service(tmp_path)

    with pytest.raises(FileContentMismatchError):
        files.store_upload(admin(), Upload("evil.pdf", b"MZ not a pdf"))

    assert not any(tmp_path.rglob("*.*"))


# ---------- what an Office file unpacks to ----------


def packed(**parts: bytes) -> bytes:
    """An Office file with these parts; `__` in a name stands for `/` and `_x_` for a dot."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name.replace("__", "/").replace("_x_", "."), content)
    return buffer.getvalue()


@pytest.fixture
def small_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(checks, "MAX_UNPACKED_BYTES", 10_000)
    monkeypatch.setattr(checks, "MAX_TEXT_BYTES", {"docx": 2_000, "xlsx": 5_000})
    monkeypatch.setattr(checks, "MAX_PARTS", 20)


XML = b"<a>" + b"x" * 3_000
PICTURE = b"\x89PNG" + bytes(3_000)


@pytest.mark.usefixtures("small_limits")
@pytest.mark.parametrize(
    ("extension", "data"),
    [
        ("docx", packed(word__document_x_xml=XML)),
        ("docx", packed(word__document_x_xml=b"<a/>", word__media__image1_x_png=XML)),
        ("docx", packed(word__document_x_xml=b"<a/>", word__media__image1_x_png=b"\xef\xbb\xbf \n" + XML)),
        (
            "docx",
            packed(
                word__document_x_xml=b"<a/>", word__media__image1_x_png=("\ufeff" + XML.decode()).encode("utf-16-le")
            ),
        ),
        ("docx", packed(word__document_x_xml=b"<a/>", word__media__image1_x_png=b" " * 3_000)),
        ("docx", packed(word__document_x_xml=b"<a/>", word__media__a_x_png=PICTURE * 4)),
        ("docx", packed(word__document_x_xml=b"<a/>", **{f"p{n}": b"" for n in range(20)})),
        ("xlsx", packed(xl__workbook_x_xml=b"<a/>", xl__sharedStrings_x_xml=XML * 2)),
    ],
    ids=["text", "xml named picture", "after a mark and spaces", "utf-16", "only spaces", "total", "parts", "xlsx"],
)
def test_a_file_that_unpacks_to_too_much_is_refused(extension: str, data: bytes) -> None:
    with pytest.raises(FileUnpacksTooLargeError):
        check_unpacked_size(extension, data)
    with pytest.raises(FileUnpacksTooLargeError):
        check_upload(f"file.{extension}", data, replace(LIMITS, max_file_bytes=100_000))


@pytest.mark.usefixtures("small_limits")
@pytest.mark.parametrize(
    ("extension", "data"),
    [
        ("docx", packed(word__document_x_xml=b"<a/>", word__media__a_x_png=PICTURE)),
        ("xlsx", packed(xl__workbook_x_xml=XML)),
        ("pdf", b"%PDF-1.7" + bytes(50_000)),
        ("docx", b"not a zip file"),
    ],
    ids=["pictures", "xlsx may hold more", "other types", "damaged"],
)
def test_other_files_are_not_refused_for_their_unpacked_size(extension: str, data: bytes) -> None:
    check_unpacked_size(extension, data)
