"""Normalization, legacy-font detection, and keyword tokens on Vietnamese, English, Chinese, and Japanese."""

import unicodedata

import pytest

from domain.ingestion.legacy_encoding import looks_like_legacy_vietnamese
from domain.ingestion.text import normalize_text
from domain.ingestion.tokens import query_tokens, tokenize

VI = "Nhân viên được nghỉ phép 12 ngày mỗi năm tại Hà Nội, Việt Nam."

# ---------- normalization ----------


def test_decomposed_vietnamese_becomes_composed() -> None:
    decomposed = unicodedata.normalize("NFD", VI)
    assert decomposed != VI
    assert normalize_text(decomposed) == VI


def test_invisible_and_control_characters_are_removed() -> None:
    text = "Nhân​viên﻿\x00 nghỉ­phép\x07"
    assert normalize_text(text) == "Nhânviên nghỉphép"


def test_whitespace_is_collapsed_but_paragraphs_kept() -> None:
    text = "Dòng  một\t　hai\r\n\r\n\r\n\r\nĐoạn   hai  \n"
    assert normalize_text(text) == "Dòng một hai\n\nĐoạn hai"


@pytest.mark.parametrize("text", [VI, "社員は毎年　十二日。", "  A  b \n\n\n c  "])
def test_normalization_is_idempotent(text: str) -> None:
    once = normalize_text(text)
    assert normalize_text(once) == once


# ---------- legacy fonts ----------


@pytest.mark.parametrize(
    "text",
    [
        "Hµ Néi lµ thñ ®« cña ViÖt Nam. Nh©n viªn ®­îc nghØ phÐp 12 ngµy mçi n¨m.",
        "Haø Noäi laø thuû ñoâ cuûa Vieät Nam. Nhaân vieân ñöôïc nghæ pheùp 12 ngaøy moãi naêm.",
    ],
    ids=["tcvn3", "vni"],
)
def test_legacy_vietnamese_fonts_are_detected(text: str) -> None:
    assert looks_like_legacy_vietnamese(text)


@pytest.mark.parametrize(
    "text",
    [
        VI * 3,
        "Employees get twelve days of paid leave per year. Café © 2026, naïve résumé.",
        "員工每年享有十二天帶薪年假。员工每年享有十二天带薪年假。",
        "社員は毎年十二日の有給休暇を取得できます。",
        "Größe für Äpfel und Bäume über München.",
    ],
    ids=["vietnamese", "english", "chinese", "japanese", "german"],
)
def test_unicode_text_is_not_flagged(text: str) -> None:
    assert not looks_like_legacy_vietnamese(text)


# ---------- tokens ----------


def test_vietnamese_and_english_split_into_lower_case_words() -> None:
    assert tokenize("Nghỉ PHÉP 12 ngày, Hà Nội!") == ["nghỉ", "phép", "12", "ngày", "hà", "nội"]
    assert tokenize("Paid-leave per year.") == ["paid", "leave", "per", "year"]


def test_decomposed_and_composed_text_give_the_same_tokens() -> None:
    assert tokenize(unicodedata.normalize("NFD", VI)) == tokenize(VI)


def test_chinese_becomes_overlapping_bigrams() -> None:
    assert tokenize("带薪年假") == ["带薪", "薪年", "年假"]
    assert tokenize("年假。病假") == ["年假", "病假"]


def test_japanese_kanji_and_kana_become_bigrams_and_single_characters_stay() -> None:
    assert tokenize("有給休暇を取得") == ["有給", "給休", "休暇", "暇を", "を取", "取得"]
    assert tokenize("年 A") == ["年", "a"]


def test_mixed_scripts_split_at_script_boundaries() -> None:
    assert tokenize("RAG検索とVector") == ["rag", "検索", "索と", "vector"]


def test_spaces_that_ocr_puts_between_cjk_characters_are_removed() -> None:
    assert normalize_text("員 工 每 年 享 有 帶 薪 年 假 。") == "員工每年享有帶薪年假。"
    assert normalize_text("社 員 は 毎 年 十 二 日") == "社員は毎年十二日"
    assert normalize_text("RAG 検索 と Vector 検 索") == "RAG 検索と Vector 検索"
    assert normalize_text("Hà Nội 河 内") == "Hà Nội 河内"
    assert tokenize(normalize_text("帶 薪 年 假")) == ["帶薪", "薪年", "年假"]


def test_query_tokens_drop_en_and_vi_stopwords_with_fallback() -> None:
    assert query_tokens("Lôi đội trưởng là ai?") == ["lôi", "đội", "trưởng"]
    assert query_tokens("Who is the strongest in the sect?") == ["strongest", "sect"]
    assert query_tokens("có không") == ["có", "không"]
