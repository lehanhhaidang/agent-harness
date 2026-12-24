"""Putting a saved credential on one outgoing request, and keeping it out of the answer."""

import base64
import json
from urllib.parse import quote, quote_plus

import httpx

from enums.http_credentials import HttpCredentialKind
from libs.hosts import host_allowed
from libs.outbound_http import OutboundNetworkCheck
from services.http_credentials.contracts import HttpAuth
from services.workflows.run_contracts import NodeFailedError

HIDDEN = b"***"
MIN_HIDDEN_LENGTH = 8
"""Shorter secrets are ordinary text too often: hiding them would damage the answer."""


def check_target(auth: HttpAuth, url: httpx.URL, network: OutboundNetworkCheck) -> None:
    """Raises `NodeFailedError` when the credential may not go to `url`."""
    host = url.raw_host.decode("ascii")
    if not host_allowed(host, auth.allowed_hosts):
        raise NodeFailedError(
            "credential_host_not_allowed",
            f"The credential of this step may not be sent to {host}. Nothing was sent.",
            retryable=False,
        )
    if url.scheme != "https" and not network.in_allowed_network(str(url)):
        raise NodeFailedError(
            "credential_needs_https", "A credential is only sent over https. Nothing was sent.", retryable=False
        )


def with_auth(auth: HttpAuth, url: httpx.URL, headers: dict[str, str]) -> tuple[httpx.URL, dict[str, str]]:
    """The URL and headers with the credential, which replaces a parameter or header of the same name."""
    values = auth.values
    if auth.kind is HttpCredentialKind.QUERY:
        return url.copy_set_param(values["name"], values["value"]), headers
    if auth.kind is HttpCredentialKind.HEADERS:
        added = dict(values)
    elif auth.kind is HttpCredentialKind.HEADER:
        added = {values["name"]: values["value"]}
    elif auth.kind is HttpCredentialKind.BASIC:
        added = {"Authorization": f"Basic {_pair(auth)}"}
    else:
        added = {"Authorization": f"Bearer {values['token']}"}
    replaced = {name.lower() for name in added}
    return url, {**{k: v for k, v in headers.items() if k.lower() not in replaced}, **added}


def without_secret(auth: HttpAuth, data: bytes) -> bytes:
    """`data` with the secret hidden: some services repeat the request, or the full URL of the next page."""
    if auth.kind is HttpCredentialKind.BASIC:
        secrets = [auth.values.get("password", ""), _pair(auth)]
    elif auth.kind is HttpCredentialKind.HEADERS:
        secrets = list(auth.values.values())
    else:
        secrets = [auth.values["token" if auth.kind is HttpCredentialKind.BEARER else "value"]]
    forms = {
        form
        for secret in secrets
        if len(secret) >= MIN_HIDDEN_LENGTH
        for form in (
            secret,
            quote(secret, safe=""),
            quote_plus(secret),
            json.dumps(secret)[1:-1],
            json.dumps(secret, ensure_ascii=False)[1:-1],
        )
    }
    for form in sorted(forms, key=len, reverse=True):
        data = data.replace(form.encode(), HIDDEN)
    return data


def _pair(auth: HttpAuth) -> str:
    pair = f"{auth.values['username']}:{auth.values.get('password', '')}"
    return base64.b64encode(pair.encode()).decode()
