"""Saved HTTP credentials: list, add, edit, delete, and hand to a workflow run."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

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
}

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
        values = _checked(kind, merge_and_validate(SCHEMAS[kind], submitted, None))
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
        schema = SCHEMAS[record.kind]
        values = stored
        if submitted is not None:
            values = _checked(record.kind, merge_and_validate(schema, submitted, stored))
        allowed = record.allowed_hosts if hosts is None else _hosts(hosts)
        if _reaches_further(allowed, record.allowed_hosts) and not _entered_again(schema, stored, submitted or {}):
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
        return HttpAuth(record.kind, record.allowed_hosts, self._values(workspace_id, record))

    # ---------- helpers ----------

    def _view(
        self, ws: WorkspaceId, record: HttpCredentialRecord, used_by: tuple[WorkflowUse, ...]
    ) -> HttpCredentialView:
        return HttpCredentialView(record, mask_values(SCHEMAS[record.kind], self._values(ws, record)), used_by)

    def _values(self, ws: WorkspaceId, record: HttpCredentialRecord) -> CredentialValues:
        decoded = json.loads(self.cipher.decrypt(record.encrypted_values, _context(ws, record.id)))
        return {str(k): str(v) for k, v in decoded.items()}

    def _encrypt(self, ws: WorkspaceId, credential_id: HttpCredentialId, values: CredentialValues) -> str:
        return self.cipher.encrypt(json.dumps(dict(values)), _context(ws, credential_id))


def _context(workspace_id: WorkspaceId, credential_id: HttpCredentialId) -> str:
    return f"http-credential:{workspace_id}:{credential_id}"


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


def _checked(kind: HttpCredentialKind, values: dict[str, str]) -> dict[str, str]:
    """What a header can carry; other text would fail only when a workflow runs."""
    if kind is HttpCredentialKind.HEADER and (
        not _HEADER_NAME.fullmatch(values["name"]) or values["name"].lower() in _CONNECTION_HEADERS
    ):
        raise InvalidHttpCredentialError("This header name cannot carry a credential.")
    if kind is HttpCredentialKind.BASIC and ":" in values["username"]:
        raise InvalidHttpCredentialError("The user name cannot contain a colon.")
    sent_as_is = {HttpCredentialKind.BEARER: "token", HttpCredentialKind.HEADER: "value"}.get(kind)
    if sent_as_is and not (values[sent_as_is].isascii() and values[sent_as_is].isprintable()):
        raise InvalidHttpCredentialError("The secret has characters a header cannot carry.")
    return values


def _reaches_further(hosts: tuple[str, ...], before: tuple[str, ...]) -> bool:
    return any(h not in before and (h.startswith("*.") or not host_allowed(h, before)) for h in hosts)


def _entered_again(schema: tuple[FormField, ...], stored: CredentialValues, submitted: Mapping[str, str]) -> bool:
    secret = next(field.name for field in schema if field.type is FieldType.SECRET)
    entered = submitted.get(secret, "").strip()
    return bool(entered) and entered != mask_secret(stored.get(secret, ""))
