"""The request field of every endpoint that sets a password."""

import string
from typing import Annotated

from pydantic import AfterValidator, Field

from services.accounts.contracts import PASSWORD_MAX, PASSWORD_MIN


def _check_characters(password: str) -> str:
    if not (
        any(char.isupper() for char in password)
        and any(char.islower() for char in password)
        and any(char in string.digits for char in password)
    ):
        raise ValueError("The password needs an upper-case letter, a lower-case letter, and a digit.")
    return password


NewPassword = Annotated[
    str,
    Field(
        min_length=PASSWORD_MIN,
        max_length=PASSWORD_MAX,
        description="With at least one upper-case letter, one lower-case letter, and one digit.",
    ),
    AfterValidator(_check_characters),
]
