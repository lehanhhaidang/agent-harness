"""Saved HTTP credentials: list, add, edit, delete, and hand to a workflow run."""

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID

from enums.http_credentials import HttpCredentialKind
from enums.providers import FieldType
from libs.caller import AdminCaller, WorkspaceId
from libs.hosts import host_allowed
from services.http_credentials.contracts import (
    HttpAuth,
    HttpCredentialChange,
    HttpCredentialId,
    HttpCredentialInUseError,
    HttpCredentialRecord,
    HttpCredentialSecretNeededError,
    HttpCredentialStore,
    HttpCredentialView,
    InvalidHttpCredentialError,
    NewHttpCredential,
    WorkflowUse,
)
from services.providers.contracts import CredentialCipher, CredentialValues, FormField
from services.providers.credentials import mask_secret, mask_values, merge_and_validate

MAX_NAME_LENGTH = 100
MAX_HOSTS = 20
MAX_HOST_LENGTH = 253
MAX_HEADERS = 10
DEFAULT_MAX_PER_WORKSPACE = 50

_NAME = FormField(name="name", label="Name", type=FieldType.TEXT, required=True)
_VALUE = FormField(name="value", label="Value", type=FieldType.SECRET, required=True)
SCHEMAS: Mapping[HttpCredentialKind, tuple[FormField, ...]] = {
    HttpCredentialKind.BEARER: (FormField(name="token", label="Token", type=FieldType.SECRET, required=True),),
    HttpCredentialKind.BASIC: (
        FormField(name="username", label="User name", type=FieldType.TEXT, required=True),
        FormField(name="password", label="Password", type=FieldType.SECRET),
    ),
    HttpCredentialKind.HEADER: (_NAME, _VALUE),
    HttpCredentialKind.QUERY: (_NAME, _VALUE),
    HttpCredentialKind.OAUTH2_CLIENT: (
        FormField(name="token_url", label="Token address", type=FieldType.TEXT, required=True),
        FormField(name="client_id", label="Client id", type=FieldType.TEXT, required=True),
        FormField(name="client_secret", label="Client secret", type=FieldType.SECRET, required=True),
        FormField(name="scope", label="Scope", type=FieldType.TEXT),
        FormField(
            name="client_auth",
            label="Client named in",
            type=FieldType.SELECT,
            options=("header", "body"),
            default="header",
        ),
    ),
}
SCHEMAS = {
    **SCHEMAS,
    HttpCredentialKind.OAUTH2_USER: (
        FormField(name="auth_url", label="Sign-in address", type=FieldType.TEXT, required=True),
        *SCHEMAS[HttpCredentialKind.OAUTH2_CLIENT],
    ),
}
"""Every kind but `HEADERS`, whose fields are the headers themselves."""
SIGN_IN_VALUES = frozenset({"refresh_token", "access_token"})
"""Kept with an `OAUTH2_USER` credential once an admin signed in, and never shown."""

_LABEL = r"[a-z0-9_](?:[a-z0-9_-]*[a-z0-9_])?"
_HOST = re.compile(rf"(?:\*\.{_LABEL}\.)?{_LABEL}(?:\.{_LABEL})*")
"""A host name, or `*.` before at least two labels, so nobody allows a whole top-level domain."""
_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+")
_CONNECTION_HEADERS = frozenset(
    {"host", "content-length", "content-type", "transfer-encoding", "connection", "upgrade", "te", "trailer"}
)
"""Headers that describe the request itself; as a credential they would only break it."""


@dataclass(frozen=True, slots=True)
class HttpCredentialService:
    """Every admin (owner or admin) may manage credentials.

    Invariant: a stored secret is not sent to a host added later unless the admin enters the secret again, so
    someone who can edit a credential without knowing it cannot aim it at their own server.
    """

    store: HttpCredentialStore
    cipher: CredentialCipher
    new_id: Callable[[], HttpCredentialId]
    max_per_workspace: Callable[[], int] = lambda: DEFAULT_MAX_PER_WORKSPACE

    def all(self, caller: AdminCaller) -> list[HttpCredentialView]:
        uses = self.store.uses(caller.workspace_id)
        records = self.store.list(caller.workspace_id)
        return [self._view(caller.workspace_id, r, uses.get(r.id, ())) for r in records]

    def create(
        self,
        caller: AdminCaller,
        name: str,
        kind: HttpCredentialKind,
        hosts: Sequence[str],
        submitted: Mapping[str, str],
    ) -> HttpCredentialView:
        """Raises `InvalidHttpCredentialError`, `InvalidCredentialsInputError`, or the store's errors."""
        values = _checked(kind, merge_and_validate(_schema(kind, submitted), submitted, None))
        credential_id = self.new_id()
        new = NewHttpCredential(
            id=credential_id,
            name=_name(name),
            kind=kind,
            allowed_hosts=_hosts(hosts),
            encrypted_values=self._encrypt(caller.workspace_id, credential_id, values),
        )
        record = self.store.create(caller.workspace_id, new, max_per_workspace=self.max_per_workspace())
        return self._view(caller.workspace_id, record, ())

    def update(
        self,
        caller: AdminCaller,
        credential_id: HttpCredentialId,
        name: str | None = None,
        hosts: Sequence[str] | None = None,
        submitted: Mapping[str, str] | None = None,
    ) -> HttpCredentialView:
        """None keeps the stored value, and so does a masked secret.

        Raises `HttpCredentialNotFoundError`, `HttpCredentialSecretNeededError`, and the errors of `create`.
        """
        ws = caller.workspace_id
        record = self.store.get(ws, credential_id)
        stored = self._values(ws, record)
        values = stored
        if submitted is not None:
            if record.kind is HttpCredentialKind.HEADERS:
                _refuse_moved_masks(submitted, stored)
            schema = _schema(record.kind, submitted)
            values = _checked(record.kind, merge_and_validate(schema, submitted, stored))
            if record.kind is HttpCredentialKind.OAUTH2_USER and values == _shown(stored):
                values = stored  # nothing changed, so the sign-in still counts
        allowed = record.allowed_hosts if hosts is None else _hosts(hosts)
        elsewhere = _reaches_further(allowed, record.allowed_hosts) or values.get("token_url") != stored.get(
            "token_url"
        )
        if elsewhere and not _entered_again(_schema(record.kind, values), stored, submitted or {}):
            raise HttpCredentialSecretNeededError
        change = HttpCredentialChange(
            name=record.name if name is None else _name(name),
            allowed_hosts=allowed,
            encrypted_values=self._encrypt(ws, credential_id, values),
        )
        updated = self.store.update(ws, credential_id, change)
        return self._view(ws, updated, self.store.uses(ws).get(credential_id, ()))

    def delete(self, caller: AdminCaller, credential_id: HttpCredentialId) -> None:
        """Raises `HttpCredentialNotFoundError`, or `HttpCredentialInUseError` while a workflow uses it.

        A draft saved between the check and the delete keeps a dangling id; its runs then fail without sending."""
        self.store.get(caller.workspace_id, credential_id)
        used_by = self.store.uses(caller.workspace_id).get(credential_id, ())
        if used_by:
            raise HttpCredentialInUseError(used_by)
        self.store.delete(caller.workspace_id, credential_id)

    def auth(self, workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> HttpAuth:
        """For a request about to be sent. Raises `HttpCredentialNotFoundError`."""
        record = self.store.get(workspace_id, credential_id)
        saved = hashlib.sha256(record.encrypted_values.encode()).hexdigest()[:16]
        key = f"{workspace_id}:{record.id}:{saved}"
        return HttpAuth(record.kind, record.allowed_hosts, self._values(workspace_id, record), key)

    # ---------- the tokens of a sign-in (spec W11-03) ----------

    def reload(self, key: str) -> HttpAuth:
        """The credential `HttpAuth.key` names, as it is now. Raises `HttpCredentialNotFoundError`."""
        return self.auth(*_named(key))

    def keep(self, key: str, tokens: Mapping[str, str]) -> HttpAuth:
        """Save tokens with the credential; its key changes. Raises `HttpCredentialNotFoundError`."""
        workspace_id, credential_id = _named(key)
        record = self.store.get(workspace_id, credential_id)
        kept = {name: value for name, value in tokens.items() if name in SIGN_IN_VALUES}
        values = {**_shown(self._values(workspace_id, record)), **kept}
        change = HttpCredentialChange(
            name=record.name,
            allowed_hosts=record.allowed_hosts,
            encrypted_values=self._encrypt(workspace_id, credential_id, values),
        )
        self.store.update(workspace_id, credential_id, change)
        return self.auth(workspace_id, credential_id)

    # ---------- helpers ----------

    def _view(
        self, ws: WorkspaceId, record: HttpCredentialRecord, used_by: tuple[WorkflowUse, ...]
    ) -> HttpCredentialView:
        values = self._values(ws, record)
        signed_in = None
        if record.kind is HttpCredentialKind.OAUTH2_USER:
            signed_in = bool(SIGN_IN_VALUES & values.keys())
            values = _shown(values)
        return HttpCredentialView(record, mask_values(_schema(record.kind, values), values), used_by, signed_in)

    def _values(self, ws: WorkspaceId, record: HttpCredentialRecord) -> CredentialValues:
        decoded = json.loads(self.cipher.decrypt(record.encrypted_values, _context(ws, record.id)))
        return {str(k): str(v) for k, v in decoded.items()}

    def _encrypt(self, ws: WorkspaceId, credential_id: HttpCredentialId, values: CredentialValues) -> str:
        return self.cipher.encrypt(json.dumps(dict(values)), _context(ws, credential_id))


def _context(workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> str:
    return f"http-credential:{workspace_id}:{credential_id}"


def _shown(values: CredentialValues) -> dict[str, str]:
    return {name: value for name, value in values.items() if name not in SIGN_IN_VALUES}


def _named(key: str) -> tuple[WorkspaceId, HttpCredentialId]:
    workspace_id, credential_id, _ = key.split(":")
    return WorkspaceId(UUID(workspace_id)), HttpCredentialId(UUID(credential_id))


def _name(name: str) -> str:
    clean = name.strip()
    if not clean or len(clean) > MAX_NAME_LENGTH:
        raise InvalidHttpCredentialError(f"Give the credential a name of 1 to {MAX_NAME_LENGTH} characters.")
    return clean


def _hosts(hosts: Sequence[str]) -> tuple[str, ...]:
    clean = tuple(dict.fromkeys(host.strip().lower().rstrip(".") for host in hosts if host.strip()))
    if not clean or len(clean) > MAX_HOSTS:
        raise InvalidHttpCredentialError(f"Enter 1 to {MAX_HOSTS} hosts the credential may be sent to.")
    for host in clean:
        if len(host) > MAX_HOST_LENGTH or not _HOST.fullmatch(host):
            raise InvalidHttpCredentialError(
                f"{host[:80]!r} is not a host. Write api.example.com, or *.example.com for its subdomains."
            )
    return clean


def _schema(kind: HttpCredentialKind, values: Mapping[str, str]) -> tuple[FormField, ...]:
    if kind is not HttpCredentialKind.HEADERS:
        return SCHEMAS[kind]
    return tuple(FormField(name=name, label=name, type=FieldType.SECRET, required=True) for name in values)


def _refuse_moved_masks(submitted: Mapping[str, str], stored: CredentialValues) -> None:
    """A masked value under another name is not the secret, only its picture."""
    masks = {mask_secret(value) for value in stored.values()}
    for name, value in submitted.items():
        if name not in stored and value.strip() in masks:
            raise InvalidHttpCredentialError(f"Enter the value of {name} again.")


def _checked(kind: HttpCredentialKind, values: dict[str, str]) -> dict[str, str]:
    """What a header can carry; other text would fail only when a workflow runs."""
    if kind is HttpCredentialKind.HEADERS and not 1 <= len({name.lower() for name in values}) == len(values) <= (
        MAX_HEADERS
    ):
        raise InvalidHttpCredentialError(f"Enter 1 to {MAX_HEADERS} headers with different names.")
    for name in _header_names(kind, values):
        if not _HEADER_NAME.fullmatch(name) or name.lower() in _CONNECTION_HEADERS:
            raise InvalidHttpCredentialError("This header name cannot carry a credential.")
    if kind is HttpCredentialKind.BASIC and ":" in values["username"]:
        raise InvalidHttpCredentialError("The user name cannot contain a colon.")
    for name in ("token_url", "auth_url"):
        if name in _schema_names(kind) and not _is_address(values[name]):
            raise InvalidHttpCredentialError("Enter full addresses, such as https://id.example.com/token.")
    if not all(value.isascii() and value.isprintable() for value in _sent_as_is(kind, values)):
        raise InvalidHttpCredentialError("The secret has characters a header cannot carry.")
    return values


def _schema_names(kind: HttpCredentialKind) -> set[str]:
    return {field.name for field in SCHEMAS.get(kind, ())}


def _header_names(kind: HttpCredentialKind, values: Mapping[str, str]) -> list[str]:
    if kind is HttpCredentialKind.HEADERS:
        return list(values)
    return [values["name"]] if kind is HttpCredentialKind.HEADER else []


def _sent_as_is(kind: HttpCredentialKind, values: Mapping[str, str]) -> list[str]:
    if kind is HttpCredentialKind.HEADERS:
        return list(values.values())
    name = {HttpCredentialKind.BEARER: "token", HttpCredentialKind.HEADER: "value"}.get(kind)
    return [values[name]] if name else []


def _is_address(url: str) -> bool:
    """Whether http is good enough depends on the network, so the request decides that."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname) and "@" not in parts.netloc


def _reaches_further(hosts: tuple[str, ...], before: tuple[str, ...]) -> bool:
    return any(h not in before and (h.startswith("*.") or not host_allowed(h, before)) for h in hosts)


def _entered_again(schema: tuple[FormField, ...], stored: CredentialValues, submitted: Mapping[str, str]) -> bool:
    """Whether every secret was typed anew."""
    entered = {field.name: submitted.get(field.name, "").strip() for field in schema if field.type is FieldType.SECRET}
    return all(value and value != mask_secret(stored.get(name, "")) for name, value in entered.items())
