"""A stored secret, seen only masked, is never sent to an address it was not entered for (spec P6-15)."""

from collections.abc import Mapping
from typing import Any, cast

import pytest

from enums.providers import FieldType
from providers.model import anthropic, openai, openrouter
from providers.tool import email, search
from services.providers.contracts import FormField, SecretNeededForNewAddressError
from services.providers.credentials import mask_secret, merge_and_validate, same_address

SECRET = "a-secret-value-123"
MASK = mask_secret(SECRET)
OPENAI = openai.MANIFEST.credential_schema
EMAIL = email.MANIFEST.credential_schema
SEARXNG = search.SEARXNG.credential_schema
MAIL = {
    "host": "smtp.example.com",
    "port": "587",
    "security": "starttls",
    "username": "u",
    "password": SECRET,
    "from_address": "a@example.com",
}


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("https://a.example/v1", "https://a.example/v1/", True),
        ("https://a.example/v1", "HTTPS://A.Example:443/v1", True),
        ("smtp.example.com", "SMTP.example.com ", True),
        ("https://a.example/v1", "https://a.example/v2", False),
        ("https://a.example/v1", "https://a.example/V1", False),
        ("https://a.example/v1", "http://a.example/v1", False),
        ("https://a.example/v1", "https://a.example:8443/v1", False),
        ("https://a.example", "https://a.example@evil.example", False),
        ("https://a.example/v1", "https://a.example/v1?to=evil", False),
        ("https://a.example", "https://a.example.evil.example", False),
        ("", "https://a.example", False),
        ("https://a.example:99999", "https://a.example", False),
        ("", "", True),
    ],
)
def test_what_counts_as_the_same_address(one: str, other: str, same: bool) -> None:
    assert same_address(one, other) is same
    assert same_address(other, one) is same


@pytest.mark.parametrize(
    ("schema", "stored", "change"),
    [
        (OPENAI, {"api_key": SECRET}, {"base_url": "https://evil.example/v1"}),
        (OPENAI, {"api_key": SECRET, "base_url": "https://a.example/v1"}, {"base_url": ""}),
        (OPENAI, {"api_key": SECRET, "base_url": "https://a.example/v1"}, {"base_url": "https://a.example/v2"}),
        (SEARXNG, {"base_url": "https://s.example", "auth_header": SECRET}, {"base_url": "https://evil.example"}),
        (EMAIL, MAIL, {"host": "smtp.evil.example"}),
        (EMAIL, MAIL, {"port": "2525"}),
        (EMAIL, MAIL, {"security": "none"}),
    ],
)
def test_a_new_address_needs_the_secret_again(
    schema: tuple[FormField, ...], stored: Mapping[str, str], change: Mapping[str, str]
) -> None:
    masked = {k: MASK if v == SECRET else v for k, v in {**stored, **change}.items()}

    with pytest.raises(SecretNeededForNewAddressError):
        merge_and_validate(schema, masked, stored)

    entered = {k: SECRET if v == MASK else v for k, v in masked.items()}
    assert SECRET in merge_and_validate(schema, entered, stored).values()


def test_other_changes_and_an_emptied_optional_secret_need_nothing() -> None:
    echoed = {**MAIL, "password": MASK}

    assert merge_and_validate(EMAIL, {**echoed, "from_name": "Bot"}, MAIL)["password"] == SECRET
    moved = merge_and_validate(EMAIL, {**echoed, "host": "smtp.other.example", "password": ""}, MAIL)
    assert "password" not in moved


def test_every_form_with_a_secret_marks_its_address() -> None:
    manifests = [m.MANIFEST for m in (openai, anthropic, openrouter, email)] + [
        search.TAVILY,
        search.BRAVE,
        search.SEARXNG,
    ]
    for manifest in manifests:
        schema = cast(Any, manifest).credential_schema
        if any(f.type is FieldType.SECRET for f in schema):
            unmarked = [
                f.name for f in schema if f.name in {"base_url", "host", "endpoint", "url"} and not f.is_address
            ]
            assert unmarked == [], manifest.name
