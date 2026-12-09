"""Tool names models accept (domain/tools/naming.py)."""

from domain.tools.naming import MAX_TOOL_NAME, identifier_from, model_safe_name, prefixed


def test_identifiers_are_short_lowercase_and_keep_vietnamese_readable() -> None:
    assert identifier_from("My Shop API!!") == "my_shop_api"
    assert identifier_from("Đặt hàng — Kho") == "dat_hang_kho"
    assert identifier_from("a" * 40) == "a" * 24
    assert "__" not in identifier_from("a  __  b")


def test_names_without_latin_letters_get_distinct_hashed_identifiers() -> None:
    first, second = identifier_from("人事助手"), identifier_from("経費精算")

    assert first.startswith("t_")
    assert first != second


def test_model_safe_names_replace_unsafe_characters_and_cut_long_names_with_a_hash() -> None:
    long_a, long_b = prefixed("shop", "x" * 80 + "a"), prefixed("shop", "x" * 80 + "b")

    assert model_safe_name("shop__get.order v2") == "shop__get_order_v2"
    assert len(long_a) == MAX_TOOL_NAME
    assert long_a != long_b
