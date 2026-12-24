"""Tokens of credentials that signed in with a browser (spec W11-03)."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import parse_qsl

import httpx
import pytest

from adapters.workflows.client_tokens import ClientTokens
from adapters.workflows.resource_http import GuardedResourceHttp
from enums.http_credentials import HttpCredentialKind
from services.http_credentials.contracts import HttpAuth, HttpSignInError
from services.workflows.run_contracts import NodeFailedError
from tests.unit.adapters.workflows.test_resource_http import MemoryTokens, Network

VALUES = {"auth_url": "https://id.x.test/a", "token_url": "https://id.x.test/token", "client_id": "app"}


@dataclass
class Keeper:
    """The saved credential; every save changes its key."""

    auth: HttpAuth
    saves: int = 0

    def reload(self, key: str) -> HttpAuth:
        del key
        return self.auth

    def keep(self, key: str, tokens: dict[str, str]) -> HttpAuth:
        del key
        self.saves += 1
        self.auth = replace(self.auth, values={**self.auth.values, **tokens}, key=f"k{self.saves + 1}")
        return self.auth


@dataclass
class Service:
    """Gives numbered tokens; each refresh token works once, as at X."""

    rotates: bool = True
    refuses: bool = False
    number: int = 0
    forms: list[dict[str, str]] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "id.x.test":
            return httpx.Response(200, json={"sent": request.headers["authorization"]})
        self.forms.append(dict(parse_qsl(request.content.decode())))
        if self.refuses:
            return httpx.Response(400, json={"error": "invalid_grant"})
        self.number += 1
        new = {"refresh_token": f"refresh-{self.number}"} if self.rotates else {}
        return httpx.Response(200, json={"access_token": f"access-token-{self.number}", "expires_in": 7200, **new})


@contextmanager
def _free(credential: str) -> Generator[bool]:
    del credential
    yield True


def saved(**values: str) -> Keeper:
    known = {**VALUES, "client_secret": "secret-0123", **values}
    return Keeper(HttpAuth(HttpCredentialKind.OAUTH2_USER, ("api.x.test",), known, key="k1"))


def tokens(service: Service, keeper: Keeper, store: MemoryTokens) -> tuple[ClientTokens, Any]:
    network: Any = Network(service)
    made = ClientTokens(network, network, store, keeper=keeper, lock=_free)
    return made, GuardedResourceHttp(network, network, 10_000, made)


def test_the_code_becomes_tokens_that_are_kept() -> None:
    service, keeper, store = Service(), saved(), MemoryTokens()
    made, http = tokens(service, keeper, store)
    made.exchange(keeper.auth, "the-code", "the-verifier", "https://h.test/callback")

    assert service.forms == [
        {
            "grant_type": "authorization_code",
            "code": "the-code",
            "code_verifier": "the-verifier",
            "redirect_uri": "https://h.test/callback",
        }
    ]
    assert keeper.auth.values["refresh_token"] == "refresh-1"
    answer = http.request("GET", "https://api.x.test/me", {}, None, keeper.auth)
    assert b"Bearer ***" in answer.data
    assert (service.number, store.kept) == (1, {"k2": ("access-token-1", 7140)})


def test_an_ended_token_is_renewed_and_the_new_refresh_token_saved() -> None:
    service, keeper, store = Service(), saved(refresh_token="refresh-0"), MemoryTokens()
    made, http = tokens(service, keeper, store)
    stale = keeper.auth
    http.request("GET", "https://api.x.test/me", {}, None, stale)
    assert service.forms == [{"grant_type": "refresh_token", "refresh_token": "refresh-0"}]
    assert keeper.auth.values["refresh_token"] == "refresh-1"
    # Another run read the credential before it changed: it uses what was saved, not the spent token.
    assert made.token(stale) == "access-token-1"
    assert service.number == 1


def test_a_refresh_token_that_stays_is_not_saved_again() -> None:
    service, keeper = Service(rotates=False), saved(refresh_token="refresh-0")
    made, _ = tokens(service, keeper, MemoryTokens())
    assert (made.token(keeper.auth), made.token(keeper.auth), keeper.saves) == ("access-token-1", "access-token-1", 0)


def test_without_a_sign_in_nothing_is_sent() -> None:
    service, keeper = Service(), saved()
    _, http = tokens(service, keeper, MemoryTokens())
    with pytest.raises(NodeFailedError) as failed:
        http.request("GET", "https://api.x.test/me", {}, None, keeper.auth)
    assert (failed.value.code, failed.value.retryable, service.forms) == ("credential_sign_in_needed", False, [])

    refused, keeper = Service(refuses=True), saved(refresh_token="refresh-0")
    made, _ = tokens(refused, keeper, MemoryTokens())
    with pytest.raises(NodeFailedError, match="credential_sign_in_needed"):
        made.token(keeper.auth)
    with pytest.raises(HttpSignInError, match="invalid_grant"):
        made.exchange(keeper.auth, "c", "v", "r")


def test_a_token_without_an_end_or_a_refresh_token_is_saved_for_good() -> None:
    keeper, store = saved(), MemoryTokens()
    network: Any = Network(lambda _: httpx.Response(200, json={"access_token": "forever-0123"}))
    made = ClientTokens(network, network, store, keeper=keeper, lock=_free)
    made.exchange(keeper.auth, "c", "v", "r")
    store.kept.clear()
    assert made.token(keeper.auth) == "forever-0123"
