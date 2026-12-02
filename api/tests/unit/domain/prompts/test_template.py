import pytest

from domain.prompts.template import (
    MAX_PROMPT_LENGTH,
    PromptTooLongError,
    check_prompt,
    render_prompt,
    template_variables,
)


def test_render_substitutes_dotted_variables_and_blanks_missing_ones() -> None:
    template = "Hi {{ user.name }}, you are {{role}}. {{unknown.value}}!"

    assert render_prompt(template, {"user.name": "An", "role": "accountant"}) == "Hi An, you are accountant. !"


def test_variables_are_listed_once_in_first_use_order() -> None:
    assert template_variables("{{b}} {{a.x}} {{b}}") == ["b", "a.x"]


def test_text_that_is_not_a_variable_is_left_alone() -> None:
    template = "Use {single} braces, {{ 1bad }} and {{a..b}} as is."

    assert render_prompt(template, {}) == template


def test_overly_long_prompts_are_rejected() -> None:
    with pytest.raises(PromptTooLongError):
        check_prompt("x" * (MAX_PROMPT_LENGTH + 1))
