import pytest
from pydantic import TypeAdapter, ValidationError

from controllers.console.passwords import NewPassword

FIELD = TypeAdapter(NewPassword)


@pytest.mark.parametrize("password", ["Matkhau1", "Mật-Khẩu-1", "A" * 126 + "a1"])
def test_accepts_upper_lower_and_digit(password: str) -> None:
    assert FIELD.validate_python(password) == password


@pytest.mark.parametrize("password", ["Short1a", "matkhau1", "MATKHAU1", "Matkhauu", "12345678", "A" * 127 + "a1"])
def test_refuses_a_password_that_misses_a_rule(password: str) -> None:
    with pytest.raises(ValidationError):
        FIELD.validate_python(password)
