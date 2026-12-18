"""Preparing extracted text: normalization, warnings, and the knowledge base's chunk mode."""

import unicodedata

import pytest

from domain.ingestion.chunking import Chunk, ParentChunk, Section
from enums.knowledge import ParentMode
from services.ingestion.contracts import ExtractedDocument, ReadError, ReadFailure, ReadWarning
from services.ingestion.preparation import prepare
from services.knowledge.contracts import GeneralChunking, ParentChildChunking

VI = "Nhân viên được nghỉ phép 12 ngày mỗi năm.\n\nNghỉ ốm cần giấy bác sĩ."


def extracted(*texts: str) -> ExtractedDocument:
    return ExtractedDocument(sections=tuple(Section(t, page=i) for i, t in enumerate(texts, start=1)))


def test_general_mode_normalizes_and_chunks() -> None:
    prepared = prepare(extracted(unicodedata.normalize("NFD", VI) + "​"), GeneralChunking(max_chars=50, overlap_chars=0))

    assert all(isinstance(c, Chunk) for c in prepared.chunks)
    assert [c.content for c in prepared.chunks] == [
        "Nhân viên được nghỉ phép 12 ngày mỗi năm.",
        "Nghỉ ốm cần giấy bác sĩ.",
    ]
    assert prepared.char_count == len(VI)
    assert prepared.warnings == ()


def test_parent_child_modes() -> None:
    paragraph = prepare(extracted(VI), ParentChildChunking(parent_max_chars=100, child_max_chars=50))
    full = prepare(extracted(VI, "Second page."), ParentChildChunking(parent_mode=ParentMode.FULL_DOCUMENT))

    assert all(isinstance(c, ParentChunk) for c in paragraph.chunks)
    assert len(full.chunks) == 1
    [parent] = full.chunks
    assert isinstance(parent, ParentChunk)
    assert parent.content.endswith("Second page.")


def test_legacy_fonts_are_warned_about() -> None:
    legacy = "Hµ Néi lµ thñ ®« cña ViÖt Nam. Nh©n viªn ®­îc nghØ phÐp 12 ngµy mçi n¨m."

    prepared = prepare(extracted(legacy), GeneralChunking())

    assert prepared.warnings == (ReadWarning.LEGACY_VIETNAMESE_FONT,)


def test_text_that_normalizes_to_nothing_is_refused() -> None:
    with pytest.raises(ReadError) as raised:
        prepare(extracted("​​", " \x00 "), GeneralChunking())
    assert raised.value.failure is ReadFailure.NO_TEXT


def test_repeated_running_headers_and_footers_are_stripped_on_multipage_pdfs() -> None:
    pages = tuple(Section(f"Quang Âm Chi Ngoại\nNội dung trang số {i}.\nTrang {i}", page=i) for i in range(1, 8))
    prepared = prepare(
        ExtractedDocument(sections=pages, continuous=True), GeneralChunking(max_chars=500, overlap_chars=0)
    )

    combined = "\n".join(c.content for c in prepared.chunks)
    assert "Quang Âm Chi Ngoại" not in combined
    assert "Trang 1" not in combined
    assert "Trang 7" not in combined
    assert "Nội dung trang số 1." in combined
    assert "Nội dung trang số 7." in combined


def test_short_documents_and_non_continuous_tables_keep_repeated_lines() -> None:
    short = tuple(Section(f"Header\nBody {i}\nPage {i}", page=i) for i in range(1, 4))
    short_prepared = prepare(
        ExtractedDocument(sections=short, continuous=True), GeneralChunking(max_chars=500, overlap_chars=0)
    )
    assert "Header" in short_prepared.chunks[0].content

    rows = tuple(Section("col: val\nstatus: ok", page=i) for i in range(1, 8))
    table_prepared = prepare(
        ExtractedDocument(sections=rows, continuous=False), GeneralChunking(max_chars=500, overlap_chars=0)
    )
    assert len(table_prepared.chunks) == 7
    assert all("col: val" in c.content for c in table_prepared.chunks)
