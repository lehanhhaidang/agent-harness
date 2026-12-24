"""Signing in to a service with a browser, for credentials of kind `OAUTH2_USER` (spec W11-03).

Invariants:
- A sign-in belongs to the admin and workspace that started it, works once, and expires within minutes.
- The callback address comes only from the operator's `PUBLIC_URL`, never from a request header.
- The tokens go to the credential as it was when the sign-in started, or nowhere.
"""

import base64
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

from enums.http_credentials import HttpCredentialKind
from libs.caller import AdminCaller, WorkspaceId
from services.http_credentials.contracts import (
    HttpAuth,
    HttpCredentialId,
    HttpCredentialNotFoundError,
    HttpSignInError,
    HttpSignInExpiredError,
    InvalidHttpCredentialError,
    SignInAddressMissingError,
)
from services.http_credentials.service import HttpCredentialService

CALLBACK_PATH = "/console/api/http-credentials/oauth/callback"


@dataclass(frozen=True, slots=True)
class PendingHttpSignIn:
    workspace_id: WorkspaceId
    account_id: UUID
    credential_id: HttpCredentialId
    verifier: str
    key: str
    """Names the saved state of the credential that signs in."""


class HttpSignInStore(Protocol):
    def put(self, state: str, sign_in: PendingHttpSignIn) -> None: ...

    def take(self, state: str) -> PendingHttpSignIn | None:
        """Returns it once."""
        ...


class CodeExchange(Protocol):
    def exchange(self, auth: HttpAuth, code: str, verifier: str, redirect_uri: str) -> None:
        """Trade the code for tokens and keep them for the credential. Raises `HttpSignInError`."""
        ...


@dataclass(frozen=True, slots=True)
class HttpSignInService:
    credentials: HttpCredentialService
    sign_ins: HttpSignInStore
    tokens: CodeExchange
    new_secret: Callable[[], str]
    """A random URL-safe string of at least 43 characters, as PKCE requires."""
    public_url: str | None = None

    @property
    def callback_url(self) -> str | None:
        """What the admin registers at the service; None without `PUBLIC_URL`."""
        return f"{self.public_url.rstrip('/')}{CALLBACK_PATH}" if self.public_url else None

    def start(self, caller: AdminCaller, credential_id: HttpCredentialId) -> str:
        """The address to open in the browser. Raises `HttpCredentialNotFoundError`, `InvalidHttpCredentialError`, or
        `SignInAddressMissingError`."""
        auth = self.credentials.auth(caller.workspace_id, credential_id)
        if self.callback_url is None:
            raise SignInAddressMissingError
        if auth.kind is not HttpCredentialKind.OAUTH2_USER:
            raise InvalidHttpCredentialError("This credential does not sign in with a browser.")
        verifier, state = self.new_secret(), self.new_secret()
        pending = PendingHttpSignIn(caller.workspace_id, caller.account_id, credential_id, verifier, auth.key)
        self.sign_ins.put(state, pending)
        return _authorization_url(auth, self.callback_url, state, verifier)

    def finish(self, caller: AdminCaller, state: str, code: str, error: str) -> HttpCredentialId:
        """Raises `HttpSignInError`."""
        pending = self.sign_ins.take(state)
        if pending is None or (pending.account_id, pending.workspace_id) != (caller.account_id, caller.workspace_id):
            raise HttpSignInExpiredError
        if error or not code:
            raise HttpSignInError(f"The service answered: {(error or 'no code')[:300]}")
        try:
            auth = self.credentials.auth(caller.workspace_id, pending.credential_id)
        except HttpCredentialNotFoundError as gone:
            raise HttpSignInExpiredError from gone
        if auth.key != pending.key or self.callback_url is None:
            raise HttpSignInExpiredError
        self.tokens.exchange(auth, code, pending.verifier, self.callback_url)
        return pending.credential_id


def _authorization_url(auth: HttpAuth, redirect_uri: str, state: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {
        "response_type": "code",
        "client_id": auth.values["client_id"],
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        **({"scope": auth.values["scope"]} if auth.values.get("scope") else {}),
    }
    parts = urlsplit(auth.values["auth_url"])
    return urlunsplit(parts._replace(query=urlencode([*parse_qsl(parts.query), *query.items()]), fragment=""))
