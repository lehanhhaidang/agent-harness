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
    assert all(child.content in parent.content for parent in parents for child in parent.children)
    assert all(len(child.content) <= 60 for parent in parents for child in parent.children)
    assert {p.page for p in parents} == {3}


def test_full_document_parent_holds_every_section() -> None:
    [parent] = full_document_parent_chunk([Section(EN, page=1), Section(ZH, page=2)], child_max_chars=50)

    assert EN in parent.content
    assert ZH in parent.content
    assert all(len(child.content) <= 50 for child in parent.children)
    assert not any("leave" in child.content and "年假" in child.content for child in parent.children)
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


# ---------- sections ----------


def test_a_docx_like_document_gives_one_chunk_with_its_heading_path() -> None:
    text = "# Nghỉ phép\n\n## Nghỉ không lương\n\nTối đa ba mươi ngày mỗi năm."

    [chunk] = general_chunks([Section(text)], 500, 50, continuous=True)

    assert chunk.heading == "Nghỉ phép > Nghỉ không lương"
    assert chunk.content == "## Nghỉ không lương\n\nTối đa ba mươi ngày mỗi năm."


def test_every_chunk_of_a_long_article_carries_its_heading() -> None:
    body = "Bên vi phạm chịu phạt tám phần trăm giá trị phần nghĩa vụ bị vi phạm. " * 12
    pages = [Section(f"Điều 7. Phạt vi phạm\n{body}", page=1), Section("Điều 8. Hiệu lực\nTừ ngày ký.", page=2)]

    chunks = general_chunks(pages, 500, 50, continuous=True)

    assert [c.heading for c in chunks] == ["Điều 7. Phạt vi phạm"] * 2 + ["Điều 8. Hiệu lực"]
    assert [c.page for c in chunks] == [1, 1, 2]
    assert "Điều 7" not in chunks[1].content
    assert "phạt" not in chunks[2].content


def test_text_before_the_first_heading_has_no_heading() -> None:
    chunks = general_chunks([Section("Lời nói đầu.\n\n# Phần chính\n\nNội dung.")], 500, 0, continuous=True)

    assert [(c.heading, c.content) for c in chunks] == [
        ("", "Lời nói đầu."),
        ("Phần chính", "# Phần chính\n\nNội dung."),
    ]


def test_a_heading_with_nothing_under_it_is_not_lost() -> None:
    chunks = general_chunks([Section("# A\n\n## B\n\n# C\n\nText.")], 500, 0, continuous=True)

    assert [(c.heading, c.content) for c in chunks] == [("A > B", "## B"), ("C", "# C\n\nText.")]


def test_a_long_heading_path_keeps_the_nearest_headings() -> None:
    names = [f"{letter * 90}" for letter in "abc"]
    text = "\n".join(f"{'#' * level} {name}" for level, name in enumerate(names, start=1))

    [chunk] = general_chunks([Section(text + "\nText.")], 1000, 0, continuous=True)

    assert chunk.heading == " > ".join(names[1:])


def test_parents_follow_sections_and_children_carry_the_heading() -> None:
    text = "# Một\n\n" + "Câu thứ nhất. " * 20 + "\n\n# Hai\n\nCâu thứ hai."

    parents = paragraph_parent_chunks([Section(text)], 1000, 100, continuous=True)
    [whole] = full_document_parent_chunk([Section(text)], 100, continuous=True)

    assert [p.heading for p in parents] == ["Một", "Hai"]
    assert all(child.heading == parent.heading for parent in parents for child in parent.children)
    assert (whole.heading, whole.content) == ("", text)
    assert {child.heading for child in whole.children} == {"Một", "Hai"}


def test_records_never_get_headings() -> None:
    [chunk] = general_chunks([Section("# not: a heading\nChương 1: x")], 500, 0, continuous=False)

    assert chunk.heading == ""


# ---------- tables and code ----------

HEADER = "| Mã | Giá |\n| --- | --- |\n"


def test_every_piece_of_a_long_table_starts_with_its_header() -> None:
    rows = [f"| SP{i} | {i}000 đồng một cái |" for i in range(60)]

    chunks = split_text(HEADER + "\n".join(rows), 500, overlap_chars=50)

    assert len(chunks) > 2
    assert all(c.startswith(HEADER) and len(c) <= 500 for c in chunks)
    assert [line for c in chunks for line in c.splitlines()[2:]] == rows


def test_the_heading_of_a_long_table_is_not_a_chunk_of_its_own() -> None:
    rows = "\n".join(f"| SP{i} | {i}000 đồng |" for i in range(60))

    chunks = general_chunks([Section(f"# Bảng giá\n\n{HEADER}{rows}")], 300, 0, continuous=True)

    assert all(c.content.startswith(HEADER) and c.heading == "Bảng giá" for c in chunks)


def test_a_table_that_fits_stays_whole_beside_long_text() -> None:
    table = HEADER + "| SP1 | 1000 |\n| SP2 | 2000 |"
    text = "Lời giới thiệu khá dài về bảng giá này. " * 4 + "\n" + table + "\nGhi chú cuối bảng. " * 8

    assert any(table in c for c in split_text(text, 160))


def test_a_row_longer_than_a_chunk_is_cut_like_text() -> None:
    chunks = split_text(HEADER + "| SP1 | " + "rất dài " * 60 + "|\n| SP2 | 2000 |", 120)

    assert all(len(c) <= 120 for c in chunks)
    assert chunks[-1].endswith(HEADER + "| SP2 | 2000 |")


def test_a_code_fence_that_fits_stays_whole_and_a_long_one_is_cut_at_lines() -> None:
    lines = [f"run --step {i}" for i in range(12)]
    fence = "```\n" + "\n\n".join(lines) + "\n```"
    text = "Mở đầu bằng một câu dài. " * 6 + "\n\n" + fence

    assert fence in split_text(text, len(fence))
    pieces = split_text(text, 60)
    assert all(line in "\n".join(pieces).splitlines() for line in lines)
