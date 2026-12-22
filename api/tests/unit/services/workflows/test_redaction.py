"""Which fields of pinned test data are hidden."""

import pytest

from services.workflows.testing import _clean


@pytest.mark.parametrize(
    "name",
    ["token", "accessToken", "refresh_token", "X-Api-Key", "apikey", "db_password", "clientSecret", "Set-Cookie"],
)
def test_secrets_are_hidden_at_any_depth(name: str) -> None:
    assert _clean({"items": [{name: "abc"}]}) == {"items": [{name: "[redacted]"}]}


@pytest.mark.parametrize("name", ["max_tokens", "input_tokens", "token_count", "secretary", "cookie_banner"])
def test_fields_that_only_mention_a_secret_word_stay(name: str) -> None:
    assert _clean({name: 5}) == {name: 5}
