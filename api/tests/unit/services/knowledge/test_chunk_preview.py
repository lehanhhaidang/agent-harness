"""Previewing how a file is cut: files are read in the API's own memory, so only a few at once."""

from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest

from domain.ingestion.chunking import Section
from enums.accounts import WorkspaceRole
from enums.knowledge import ReaderKind
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.ingestion.contracts import ExtractedDocument, ReadError, ReadFailure
from services.knowledge import preview as module
from services.knowledge.contracts import FileId, GeneralChunking, PreviewBusyError, UnreadableFileError
from services.knowledge.preview import MAX_AT_ONCE, ChunkPreviewService

CALLER = AdminCaller(AccountId(UUID(int=1)), WorkspaceId(UUID(int=2)), WorkspaceRole.ADMIN)
FILE = FileId(UUID(int=3))


def service(read: Any) -> ChunkPreviewService:
    return ChunkPreviewService(
        store=cast(Any, SimpleNamespace(get_pending_file=lambda *_: SimpleNamespace(extension="txt", key="k"))),
        files=cast(Any, SimpleNamespace(load=lambda _key: b"text")),
        readers=cast(Any, SimpleNamespace(find=lambda _kind: SimpleNamespace(read=read))),
    )


def test_one_more_preview_than_allowed_is_told_to_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "TURN_SECONDS", 0.01)
    depth: list[int] = []

    def read(_extension: str, _data: bytes) -> ExtractedDocument:
        depth.append(1)
        previews.preview(CALLER, FILE, GeneralChunking(), ReaderKind.BUILTIN)
        return ExtractedDocument(sections=(Section("text"),))

    previews = service(read)
    with pytest.raises(PreviewBusyError):
        previews.preview(CALLER, FILE, GeneralChunking(), ReaderKind.BUILTIN)

    assert len(depth) == MAX_AT_ONCE


def test_a_file_that_cannot_be_read_gives_its_place_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "TURN_SECONDS", 0.01)

    def read(_extension: str, _data: bytes) -> ExtractedDocument:
        raise ReadError(ReadFailure.TOO_LARGE)

    previews = service(read)
    for _ in range(MAX_AT_ONCE + 1):
        with pytest.raises(UnreadableFileError) as raised:
            previews.preview(CALLER, FILE, GeneralChunking(), ReaderKind.BUILTIN)
        assert raised.value.failure == "too_large"
