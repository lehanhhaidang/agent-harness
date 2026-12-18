"""Chunking measured in characters, on Vietnamese, English, Chinese, and Japanese."""

import pytest

from domain.ingestion.chunking import (
    Section,
    full_document_parent_chunk,
    general_chunks,
    paragraph_parent_chunks,
    split_text,
)

VI = (
    "Chính sách nghỉ phép. Nhân viên chính thức được nghỉ phép 12 ngày mỗi năm, cộng thêm một ngày "
    "cho mỗi năm thâm niên. Ngày phép chưa dùng được chuyển sang năm sau, tối đa 5 ngày.\n\n"
    "Nghỉ ốm cần giấy của bác sĩ nếu nghỉ quá 2 ngày liên tiếp. Nhân viên thử việc chưa có phép năm."
)
EN = (
    "Employees get twelve days of paid leave per year. One extra day is added for each year of service. "
    "Unused leave carries over, up to five days."
)
ZH = (
    "员工每年享有十二天带薪年假。每增加一年工龄，额外增加一天。"
    "未使用的年假可以结转到下一年，最多五天。病假超过两天需要医生证明。"
)
JA = (
    "社員は毎年十二日の有給休暇を取得できます。勤続年数一年ごとに一日追加されます！"
    "未使用の休暇は翌年に繰り越せますか？最大五日までです。"
)


@pytest.mark.parametrize(
    ("text", "size", "expected"),
    [
        (
            VI,
            60,
            [
                "Chính sách nghỉ phép.",
                "Nhân viên chính thức được nghỉ phép 12 ngày mỗi năm,",
                "cộng thêm một ngày cho mỗi năm thâm niên.",
                "Ngày phép chưa dùng được chuyển sang năm sau, tối đa 5 ngày.",
                "Nghỉ ốm cần giấy của bác sĩ nếu nghỉ quá 2 ngày liên tiếp.",
                "Nhân viên thử việc chưa có phép năm.",
            ],
        ),
        (
            EN,
            60,
            [
                "Employees get twelve days of paid leave per year.",
                "One extra day is added for each year of service.",
                "Unused leave carries over, up to five days.",
            ],
        ),
        (
            JA,
            30,
            [
                "社員は毎年十二日の有給休暇を取得できます。",
                "勤続年数一年ごとに一日追加されます！",
                "未使用の休暇は翌年に繰り越せますか？最大五日までです。",
            ],
        ),
    ],
    ids=["vietnamese", "english", "japanese"],
)
def test_cuts_at_the_largest_boundary_that_fits(text: str, size: int, expected: list[str]) -> None:
    assert split_text(text, size) == expected


def test_chinese_falls_back_to_clauses_when_a_sentence_is_too_long() -> None:
    chunks = split_text(ZH, 20)

    assert chunks[0] == "员工每年享有十二天带薪年假。"
    assert all(len(c) <= 20 for c in chunks)
    assert "".join(chunks) == ZH


@pytest.mark.parametrize("text", [VI, EN, ZH, JA, "x" * 1000, "word " * 300])
@pytest.mark.parametrize("size", [10, 37, 120, 500])
def test_chunks_fit_and_lose_nothing(text: str, size: int) -> None:
    chunks = split_text(text, size)

    assert chunks
    assert all(0 < len(c) <= size for c in chunks)
    assert "".join(chunks).replace(" ", "").replace("\n", "") == text.replace(" ", "").replace("\n", "")


def test_a_sentence_exactly_at_the_limit_is_kept_whole() -> None:
    sentence = "Ngày phép chưa dùng được chuyển sang năm sau, tối đa 5 ngày."
    assert len(sentence) == 60
    assert split_text(sentence + " Câu sau.", 60)[0] == sentence


def test_overlap_repeats_the_end_of_the_previous_chunk() -> None:
    text = " ".join(f"w{i}" for i in range(60))

    chunks = split_text(text, 40, overlap_chars=15)

    for previous, current in zip(chunks, chunks[1:], strict=False):
        first_word = current.split()[0]
        assert first_word in previous[-15:].split()
        assert len(current) <= 40
    assert chunks[-1].endswith("w59")


def test_overlap_is_skipped_when_it_would_not_fit() -> None:
    assert split_text(EN, 60, overlap_chars=30) == split_text(EN, 60)


def test_cjk_overlap_cuts_at_any_character() -> None:
    chunks = split_text(ZH, 20, overlap_chars=5)

    assert all(len(c) <= 20 for c in chunks)
    assert any(previous[-5:] == current[:5] for previous, current in zip(chunks, chunks[1:], strict=False))


def test_invalid_sizes_are_refused() -> None:
    with pytest.raises(ValueError, match="overlap"):
        split_text(EN, 10, overlap_chars=10)


def test_general_chunks_keep_pages_and_number_positions() -> None:
    sections = [Section(VI, page=1), Section(JA, page=2)]

    chunks = general_chunks(sections, max_chars=80, overlap_chars=0)

    assert [c.position for c in chunks] == list(range(1, len(chunks) + 1))
    assert {c.page for c in chunks} == {1, 2}
    assert all(not ("社員" in c.content and "phép" in c.content) for c in chunks)


def test_paragraph_parents_hold_their_children() -> None:
    parents = paragraph_parent_chunks([Section(VI, page=3)], parent_max_chars=200, child_max_chars=60)

    assert len(parents) == 2
    assert parents[0].content.startswith("Chính sách nghỉ phép.")
    assert all(child in parent.content for parent in parents for child in parent.children)
    assert all(len(child) <= 60 for parent in parents for child in parent.children)
    assert {p.page for p in parents} == {3}


def test_full_document_parent_holds_every_section() -> None:
    [parent] = full_document_parent_chunk([Section(EN, page=1), Section(ZH, page=2)], child_max_chars=50)

    assert EN in parent.content
    assert ZH in parent.content
    assert all(len(child) <= 50 for child in parent.children)
    assert not any("leave" in child and "年假" in child for child in parent.children)
    assert full_document_parent_chunk([Section("  ")], 50) == []


def test_continuous_parent_child_crosses_pages_and_preserves_starting_page() -> None:
    pages = [
        Section("\n\n".join("Page one sentence. " * 10 for _ in range(4)), page=1),
        Section("\n\n".join("Page two sentence. " * 10 for _ in range(4)), page=2),
        Section("\n\n".join("Page three sentence. " * 10 for _ in range(4)), page=3),
    ]
    merged = paragraph_parent_chunks(pages, parent_max_chars=1300, child_max_chars=400, continuous=True)

    assert len(merged) == 2
    assert merged[0].page == 1
    assert "Page one" in merged[0].content
    assert "Page two" in merged[0].content
    assert merged[1].page == 2
    assert "Page two" in merged[1].content
    assert "Page three" in merged[1].content


def test_continuous_general_joins_mid_sentence_page_breaks_with_space() -> None:
    sections = [
        Section("Hứa Thanh nhìn lên bầu trời", page=1),
        Section("rồi bước vào sơn môn.", page=2),
    ]

    chunks = general_chunks(sections, max_chars=500, overlap_chars=50, continuous=True)

    assert len(chunks) == 1
    assert chunks[0].content == "Hứa Thanh nhìn lên bầu trời rồi bước vào sơn môn."
    assert chunks[0].page == 1


def test_non_continuous_sections_never_merge_rows() -> None:
    rows = [Section("name: Alice", page=None), Section("name: Bob", page=None)]

    chunks = general_chunks(rows, max_chars=1500, overlap_chars=50, continuous=False)

    assert [c.content for c in chunks] == ["name: Alice", "name: Bob"]
