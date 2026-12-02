"""Prompt templates with simple `{{name}}` variables.

Variable names are dotted identifiers such as `user.name`. There are no
conditionals or loops. A variable with no value renders as an empty string, so a
missing claim never leaks the placeholder text to the model.
"""

import re
from collections.abc import Mapping

VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*\}\}")
MAX_PROMPT_LENGTH = 50_000


class PromptTooLongError(ValueError):
    pass


def template_variables(template: str) -> list[str]:
    """Variable names used by the template, in first-use order, without duplicates."""
    return list(dict.fromkeys(match.group(1) for match in VARIABLE.finditer(template)))


def render_prompt(template: str, variables: Mapping[str, str]) -> str:
    return VARIABLE.sub(lambda match: variables.get(match.group(1), ""), template)


def check_prompt(template: str) -> None:
    """Raises `PromptTooLongError` above `MAX_PROMPT_LENGTH` characters."""
    if len(template) > MAX_PROMPT_LENGTH:
        raise PromptTooLongError
