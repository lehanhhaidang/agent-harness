"""Finding headings: Markdown first, then section words in four languages, without the look-alikes."""

import pytest

from domain.ingestion.headings import find_headings


def found(text: str) -> list[tuple[int, str]]:
    return [(h.level, h.text) for h in find_headings(text)]


def test_markdown_headings_win_and_code_is_skipped() -> None:
    text = "# Cài đặt ##\n\n```sh\n# a comment\n```\n\nChương 1: không phải\n\n### Linux\nText"

    assert found(text) == [(1, "Cài đặt"), (3, "Linux")]


def test_offsets_point_at_the_heading_line() -> None:
    text = "Mở đầu.\nĐiều 1. Phạm vi\nNội dung."

    [heading] = find_headings(text)

    assert text[heading.offset : heading.end] == "Điều 1. Phạm vi"


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("Phần I", 1),
        ("PHẦN THỨ NHẤT", 1),
        ("Part 2: Delivery", 1),
        ("Chương 73: 73: Người cũ", 2),
        ("CHAPTER IV - PAYMENT", 2),
        ("Mục 1.2 Phạm vi", 3),
        ("Section 5. Penalties.", 3),
        ("Điều 7. Phạt vi phạm", 4),
        ("Điều 7a. Phạt vi phạm", 4),
        ("Article 9", 4),
        ("第一部分 合同", 1),
        ("第二章 休暇", 2),
        ("第3节 范围", 3),
        ("第十条の二 有給休暇", 4),
    ],
)
def test_section_words_in_four_languages(line: str, level: int) -> None:
    assert found(f"{line}\nBody text starts here.") == [(level, line)]


@pytest.mark.parametrize(
    "text",
    [
        "Điều 5 của Luật này quy định về nghỉ phép.",
        "Điều 5 Luật Đất đai quy định\nviệc sử dụng đất.",
        "Điều 5, Điều 6 của Hợp đồng.",
        "theo\nđiều 5. Việc thanh toán",
        "Chapter 3 Definitions and other terms, which\nare used below.",
        "Article 7 GDPR applies.",
        "Section 5 of this Act applies to everyone.",
        "Part Into pieces",
        "1.2 Scope\nText.",
        "第三条件是付款。",
        "第五条的规定适用。",
        "Chương " + "1: rất dài " * 20,
    ],
)
def test_sentences_and_bare_numbers_are_not_headings(text: str) -> None:
    assert found(text) == []


def test_an_article_with_its_text_on_the_same_line_is_named_by_its_label() -> None:
    text = (
        "Điều 5. Bên A phải thanh toán cho Bên B trong vòng\nba mươi ngày, và\nkhông được chậm trễ.\n"
        "第六条 甲方应当按时付款，不得拖延。"
    )

    assert found(text) == [(4, "Điều 5"), (4, "第六条")]


def test_a_title_that_wraps_is_joined_but_a_list_is_not() -> None:
    assert found("Chương 73: 73: Hứa An gặp lại\nngười bạn cũ\nTrời đã tối.") == [
        (2, "Chương 73: 73: Hứa An gặp lại người bạn cũ")
    ]
    assert found("Điều 3. Giải thích từ ngữ\na) Hợp đồng là văn bản này.") == [(4, "Điều 3. Giải thích từ ngữ")]
    assert found("Chương II\nQUYỀN VÀ NGHĨA VỤ\nĐiều 4. Quyền\nText.") == [
        (2, "Chương II QUYỀN VÀ NGHĨA VỤ"),
        (4, "Điều 4. Quyền"),
    ]


def _title(number: int) -> str:
    wrapped = "\nmột đêm mưa lớn" if number % 3 == 0 else "\nThành Đông" if number % 5 == 0 else ""
    return f"Chương {number}: {number}: Hứa An gặp lại cố nhân ở bên ngoài{wrapped}"


@pytest.mark.parametrize("between", ["", "Lời nói đầu của tác giả.\nXin cảm ơn bạn đọc.\n"])
def test_a_table_of_contents_makes_no_headings_but_the_chapters_do(between: str) -> None:
    """A real book: hundreds of `Chương 73: 73: ...` lines, some wrapped, before the first chapter."""
    contents = "\n".join(f"{_title(n)}\n{n + 2}" if n % 7 == 0 else _title(n) for n in range(1, 301))
    chapters = "\n".join(f"{_title(n)}\nTrời tối.\nHắn bước đi." for n in range(1, 301))
    text = f"Mục lục\n{contents}\n{between}{chapters}"

    headings = find_headings(text)

    assert len(headings) == 300
    assert headings[0].offset == text.index(chapters)
    assert headings[2].text == "Chương 3: 3: Hứa An gặp lại cố nhân ở bên ngoài một đêm mưa lớn"


def test_part_chapter_and_article_in_a_row_are_not_a_table_of_contents() -> None:
    assert found("Phần I\nChương I\nMục 1\nĐiều 1. Phạm vi\nText.") == [
        (1, "Phần I"),
        (2, "Chương I"),
        (3, "Mục 1"),
        (4, "Điều 1. Phạm vi"),
    ]


def test_one_line_articles_in_a_row_are_not_a_table_of_contents() -> None:
    text = "\n".join(f"Điều {n}. Bên A giao hàng đợt {n} đúng hạn." for n in range(1, 6))

    assert len(find_headings(text)) == 5


def test_a_page_header_that_repeats_the_chapter_starts_no_new_section() -> None:
    page = "Chương 2: Giao hàng\n{}\n\n"
    text = page.format("Điều 4. Thời hạn\nBa ngày.") + page.format("Tiếp tục điều bốn.")

    assert found(text) == [(2, "Chương 2: Giao hàng"), (4, "Điều 4. Thời hạn")]
