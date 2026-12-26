"""Custom tool use cases: OpenAPI imports and HTTP tools (spec P3-04, items 1-8).

Every admin (owner or admin) may manage them. An HTTP tool is stored as a one-operation import, so
both share the reader, the store, and the caller.

Invariants:
- Nothing is saved by a preview.
- A saved import's server URL is not an internal address, and its kept operations fit the limit.
- Auth values and an HTTP tool's fixed headers are encrypted, bound to the workspace and the import,
  and only ever returned masked.
- Tool names are unique in the workspace: imports use their identifier as a prefix, HTTP tools are
  `http__<name>`, and identifiers never contain `__` or a reserved prefix.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

from domain.tools.naming import RESERVED_IDENTIFIERS, SEPARATOR, identifier_from, model_safe_name, prefixed
from enums.tools import ApiAuthType, ParameterLocation, ToolSource
from libs.caller import AdminCaller, WorkspaceId
from services.chat.contracts import RunTool, ToolCall, ToolOutcome
from services.providers.contracts import CredentialCipher, SecretNeededForNewAddressError
from services.providers.credentials import mask_secret, same_address
from services.tools.contracts import ToolContext, ToolDefinition
from services.tools.custom_contracts import (
    AddressChecker,
    ApiAuth,
    CallTarget,
    DocumentFetcher,
    HttpToolForm,
    ImportedTool,
    ImportPreview,
    InvalidAuthError,
    NewToolImport,
    OpenApiNoOperationsError,
    OpenApiReader,
    OpenApiTooLargeError,
    OpenApiTooManyOperationsError,
    Operation,
    OperationCaller,
    OperationDiff,
    ParsedApi,
    ToolImportId,
    ToolImportRecord,
    ToolImportStore,
    ToolNameTakenError,
    model_parameters,
)
from services.tools.http_tool_form import http_tool_document

HTTP_PREFIX = "http"


@dataclass(frozen=True, slots=True)
class CustomToolLimits:
    max_document_bytes: int = 1024 * 1024
    max_operations: int = 100


@dataclass(frozen=True, slots=True)
class DocumentSource:
    """Where a document comes from: its text, or a URL fetched through the guarded client."""

    text: str | None = None
    url: str | None = None


@dataclass(frozen=True, slots=True)
class SaveImport:
    name: str
    source: DocumentSource
    server_url: str
    operation_ids: tuple[str, ...]
    auth: ApiAuth | None
    """None keeps the stored auth when updating, and means `none` when creating."""


@dataclass(frozen=True, slots=True)
class SaveHttpTool:
    form: HttpToolForm
    auth: ApiAuth | None
    """None keeps the stored auth when updating, and means `none` when creating."""


@dataclass(frozen=True, slots=True)
class StoredSecrets:
    auth: ApiAuth
    headers: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class CustomToolService:
    store: ToolImportStore
    reader: OpenApiReader
    fetcher: DocumentFetcher
    addresses: AddressChecker
    caller: OperationCaller
    cipher: CredentialCipher
    new_id: Callable[[], UUID]
    limits: CustomToolLimits = CustomToolLimits()

    # ---------- imports ----------

    def preview(self, caller: AdminCaller, name: str, source: DocumentSource) -> ImportPreview:  # noqa: ARG002 - admin only
        """Parse and list what an import would offer; saves nothing.

        Raises `OpenApiInvalidError`, `OpenApiTooLargeError`, `OpenApiFetchError`, or `ToolUrlBlockedError`.
        """
        api = self.reader.read(self._text(source))
        identifier = identifier_from(name)
        return ImportPreview(
            api=api, tool_names={o.operation_id: prefixed(identifier, o.operation_id) for o in api.operations}
        )

    def create_import(self, caller: AdminCaller, save: SaveImport) -> ToolImportRecord:
        """Raises the preview's errors, `OpenApiNoOperationsError`, `OpenApiTooManyOperationsError`,
        `ToolUrlBlockedError`, `ToolNameTakenError`, or `InvalidAuthError`."""
        text = self._text(save.source)
        new = self._new_import(caller.workspace_id, ToolImportId(self.new_id()), save, text, save.auth or ApiAuth())
        return self.store.create(caller.workspace_id, new)

    def preview_update(self, caller: AdminCaller, import_id: ToolImportId, source: DocumentSource) -> OperationDiff:
        """What saving `source` over the import would change.

        Raises `ToolImportNotFoundError` and the preview's errors.
        """
        current = self.store.get(caller.workspace_id, import_id)
        return operation_diff(current.operations, self.reader.read(self._text(source)).operations)

    def update_import(self, caller: AdminCaller, import_id: ToolImportId, save: SaveImport) -> ToolImportRecord:
        """Replace the document, server URL, kept operations, and (when given) auth. Added operations are kept only
        when listed. Raises `ToolImportNotFoundError` and the create errors."""
        current = self.store.get(caller.workspace_id, import_id)
        secrets = self._secrets(current)
        _require_same_address(current, save.server_url, _keeps(save.auth, secrets.auth))
        auth = merged_auth(save.auth, secrets.auth)
        new = self._new_import(caller.workspace_id, import_id, save, self._text(save.source), auth)
        return self.store.replace(caller.workspace_id, import_id, new)

    def list_imports(self, caller: AdminCaller) -> list[ToolImportRecord]:
        return self.store.list(caller.workspace_id)

    def get_import(self, caller: AdminCaller, import_id: ToolImportId) -> tuple[ToolImportRecord, StoredSecrets]:
        """The import and its auth and headers, masked. Raises `ToolImportNotFoundError`."""
        record = self.store.get(caller.workspace_id, import_id)
        return record, masked(self._secrets(record))

    def delete_import(self, caller: AdminCaller, import_id: ToolImportId) -> None:
        self.store.delete(caller.workspace_id, import_id)

    # ---------- HTTP tools ----------

    def create_http_tool(self, caller: AdminCaller, save: SaveHttpTool) -> ToolImportRecord:
        """Raises `HttpToolInvalidError`, `ToolUrlBlockedError`, `ToolNameTakenError`, or `InvalidAuthError`."""
        import_id = ToolImportId(self.new_id())
        new = self._new_http_tool(caller.workspace_id, import_id, save.form, save.auth or ApiAuth(), {})
        return self.store.create(caller.workspace_id, new)

    def update_http_tool(self, caller: AdminCaller, import_id: ToolImportId, save: SaveHttpTool) -> ToolImportRecord:
        """Raises `ToolImportNotFoundError` and the create errors. Masked header values keep the stored ones."""
        current = self.store.get(caller.workspace_id, import_id)
        if current.source is not ToolSource.HTTP:
            raise InvalidAuthError("This import is not an HTTP tool.")
        secrets = self._secrets(current)
        _, server_url, _ = http_tool_document(save.form)
        kept = [v for k, v in save.form.headers.items() if _is_mask_of(v, secrets.headers.get(k))]
        _require_same_address(current, server_url, _keeps(save.auth, secrets.auth) or bool(kept))
        auth = merged_auth(save.auth, secrets.auth)
        new = self._new_http_tool(caller.workspace_id, import_id, save.form, auth, secrets.headers)
        return self.store.replace(caller.workspace_id, import_id, new)

    # ---------- the registry ----------

    def tools(self, workspace_id: WorkspaceId) -> list[ImportedTool]:
        """Every tool of every import and HTTP tool in the workspace."""
        return [
            ImportedTool(
                name=_tool_name(record, operation), operation=operation, source=record.source, import_id=record.id
            )
            for record in self.store.list(workspace_id)
            for operation in record.operations
        ]

    def definitions(self, workspace_id: WorkspaceId) -> list[ToolDefinition]:
        return [
            ToolDefinition(
                name=tool.name,
                description=tool.operation.description,
                parameters=model_parameters(tool.operation),
                source=tool.source,
                plugin=str(tool.import_id),
                hints=tool.operation.hints,
            )
            for tool in self.tools(workspace_id)
        ]

    def run_tool(self, tool: str, context: ToolContext) -> RunTool | None:
        """The named custom tool for one run, or None when the workspace has no such tool.

        Auth and fixed headers are decrypted here, for `context.workspace_id` only.
        """
        for record in self.store.list(context.workspace_id):
            for operation in record.operations:
                if _tool_name(record, operation) == tool:
                    return self._run_tool(tool, record, operation)
        return None

    # ---------- helpers ----------

    def _run_tool(self, tool: str, record: ToolImportRecord, operation: Operation) -> RunTool:
        secrets = self._secrets(record)
        target = CallTarget(
            server_url=record.server_url,
            operation=operation,
            auth=secrets.auth,
            fixed_headers=secrets.headers,
            fixed_query=_fixed_query(record.http_form),
        )

        def invoke(call: ToolCall) -> ToolOutcome:
            return self.caller.call(target, call)

        description = f"{operation.description}\n\n{operation.method} {operation.path}"
        return RunTool(name=tool, description=description, parameters=model_parameters(operation), invoke=invoke)

    def _text(self, source: DocumentSource) -> str:
        if source.url:
            self.addresses.check(source.url)
            text = self.fetcher.fetch(source.url, self.limits.max_document_bytes + 1)
        else:
            text = source.text or ""
        if len(text.encode()) > self.limits.max_document_bytes:
            raise OpenApiTooLargeError
        return text

    def _new_import(
        self, workspace_id: WorkspaceId, import_id: ToolImportId, save: SaveImport, text: str, auth: ApiAuth
    ) -> NewToolImport:
        api = self.reader.read(text)
        kept = _kept(api, save.operation_ids)
        if not kept:
            raise OpenApiNoOperationsError
        if len(kept) > self.limits.max_operations:
            raise OpenApiTooManyOperationsError
        identifier = identifier_from(save.name)
        if identifier in RESERVED_IDENTIFIERS:
            raise ToolNameTakenError(f"{identifier} is reserved; choose another name.")
        _check_unique_names([prefixed(identifier, o.operation_id) for o in kept])
        server_url = save.server_url.strip().rstrip("/")
        self.addresses.check(server_url)
        return NewToolImport(
            id=import_id,
            source=ToolSource.OPENAPI,
            name=save.name.strip(),
            identifier=identifier,
            document=text,
            server_url=server_url,
            operations=tuple(_without_secret_parameters(o, auth) for o in kept),
            encrypted_auth=self._encrypt(workspace_id, import_id, StoredSecrets(_checked(auth), {})),
        )

    def _new_http_tool(
        self,
        workspace_id: WorkspaceId,
        import_id: ToolImportId,
        form: HttpToolForm,
        auth: ApiAuth,
        stored_headers: Mapping[str, str],
    ) -> NewToolImport:
        document, server_url, _ = http_tool_document(form)
        self.addresses.check(server_url)
        [operation] = self.reader.read(document).operations
        headers = {k: _kept_secret(v, stored_headers.get(k)) for k, v in form.headers.items()}
        identifier = model_safe_name(f"{HTTP_PREFIX}{SEPARATOR}{identifier_from(form.name)}")
        return NewToolImport(
            id=import_id,
            source=ToolSource.HTTP,
            name=form.name.strip(),
            identifier=identifier,
            document=document,
            server_url=server_url,
            operations=(_without_secret_parameters(operation, auth),),
            encrypted_auth=self._encrypt(workspace_id, import_id, StoredSecrets(_checked(auth), headers)),
            http_form=_form_json(form),
        )

    def _encrypt(self, workspace_id: WorkspaceId, import_id: ToolImportId, secrets: StoredSecrets) -> str:
        payload = {"auth": _auth_json(secrets.auth), "headers": dict(secrets.headers)}
        return self.cipher.encrypt(json.dumps(payload), _context(workspace_id, import_id))

    def _secrets(self, record: ToolImportRecord) -> StoredSecrets:
        if not record.encrypted_auth:
            return StoredSecrets(ApiAuth(), {})
        data = json.loads(self.cipher.decrypt(record.encrypted_auth, _context(record.workspace_id, record.id)))
        return StoredSecrets(
            _auth_from(data.get("auth") or {}), {str(k): str(v) for k, v in data.get("headers", {}).items()}
        )


# ---------- pure helpers ----------


def operation_diff(current: Sequence[Operation], incoming: Sequence[Operation]) -> OperationDiff:
    """Compare the kept operations with a new document's, by operation id and fingerprint."""
    kept = {o.operation_id: o for o in current}
    new = {o.operation_id: o for o in incoming}
    return OperationDiff(
        added=tuple(o for o in incoming if o.operation_id not in kept),
        changed=tuple(
            o for o in incoming if o.operation_id in kept and kept[o.operation_id].fingerprint != o.fingerprint
        ),
        removed=tuple(i for i in kept if i not in new),
        unchanged=tuple(
            o for o in incoming if o.operation_id in kept and kept[o.operation_id].fingerprint == o.fingerprint
        ),
    )


def merged_auth(submitted: ApiAuth | None, stored: ApiAuth) -> ApiAuth:
    """`submitted` with a masked secret echoed back replaced by the stored one; None keeps `stored`."""
    if submitted is None:
        return stored
    return replace(submitted, value=stored.value) if _keeps(submitted, stored) else submitted


def _keeps(submitted: ApiAuth | None, stored: ApiAuth) -> bool:
    """Whether saving `submitted` keeps a stored secret."""
    if submitted is None:
        return bool(stored.value)
    return submitted.type is stored.type and _is_mask_of(submitted.value, stored.value)


def _is_mask_of(value: str, stored: str | None) -> bool:
    return bool(stored) and value == mask_secret(stored or "")


def _require_same_address(current: ToolImportRecord, server_url: str, keeps_a_secret: bool) -> None:
    """Raises `SecretNeededForNewAddressError` when a stored secret would go to another server."""
    if keeps_a_secret and not same_address(server_url, current.server_url):
        raise SecretNeededForNewAddressError


def masked(secrets: StoredSecrets) -> StoredSecrets:
    auth = secrets.auth
    return StoredSecrets(
        replace(auth, value=mask_secret(auth.value)) if auth.value else auth,
        {k: mask_secret(v) for k, v in secrets.headers.items()},
    )


def _kept_secret(value: str, stored: str | None) -> str:
    return stored if stored and _is_mask_of(value, stored) else value


def _checked(auth: ApiAuth) -> ApiAuth:
    missing = {
        ApiAuthType.API_KEY: not (
            auth.name and auth.value and auth.location in (ParameterLocation.HEADER, ParameterLocation.QUERY)
        ),
        ApiAuthType.BEARER: not auth.value,
        ApiAuthType.BASIC: not (auth.username and auth.value),
    }.get(auth.type, False)
    if missing:
        raise InvalidAuthError
    return auth


def _kept(api: ParsedApi, operation_ids: Sequence[str]) -> list[Operation]:
    wanted = set(operation_ids)
    return [o for o in api.operations if o.operation_id in wanted]


def _check_unique_names(names: list[str]) -> None:
    if len(set(names)) != len(names):
        raise ToolNameTakenError("Two operations would get the same tool name.")


def _without_secret_parameters(operation: Operation, auth: ApiAuth) -> Operation:
    """The operation without parameters that auth sets, so the model never fills them."""
    hidden = auth.secret_names
    names = [
        n for n in operation.locations if n.lower() in hidden and operation.locations[n] is not ParameterLocation.PATH
    ]
    if not names:
        return operation
    schema: dict[str, Any] = dict(operation.parameters)
    schema["properties"] = {k: v for k, v in (schema.get("properties") or {}).items() if k not in names}
    if "required" in schema:
        schema["required"] = [r for r in schema["required"] if r not in names]
    locations = {k: v for k, v in operation.locations.items() if k not in names}
    return replace(operation, parameters=schema, locations=locations)


def tool_names(record: ToolImportRecord) -> dict[str, str]:
    """Operation id → tool name, for every kept operation of `record`."""
    return {o.operation_id: _tool_name(record, o) for o in record.operations}


def _tool_name(record: ToolImportRecord, operation: Operation) -> str:
    if record.source is ToolSource.HTTP:
        return record.identifier
    return prefixed(record.identifier, operation.operation_id)


def _fixed_query(form: Mapping[str, Any] | None) -> dict[str, str]:
    if not form:
        return {}
    query = urlsplit(str(form.get("url", ""))).query
    return {k: v for k, v in parse_qsl(query, keep_blank_values=True) if not (v.startswith("{") and v.endswith("}"))}


def _form_json(form: HttpToolForm) -> dict[str, Any]:
    return {
        "name": form.name,
        "description": form.description,
        "method": form.method,
        "url": form.url,
        "parameters": [
            {
                "name": p.name,
                "type": p.type,
                "description": p.description,
                "required": p.required,
                "location": p.location,
            }
            for p in form.parameters
        ],
        "header_names": sorted(form.headers),
    }


def _auth_json(auth: ApiAuth) -> dict[str, str]:
    return {
        "type": auth.type.value,
        "location": auth.location.value if auth.location else "",
        "name": auth.name,
        "value": auth.value,
        "username": auth.username,
    }


def _auth_from(data: Mapping[str, Any]) -> ApiAuth:
    location = data.get("location")
    return ApiAuth(
        type=ApiAuthType(data.get("type") or ApiAuthType.NONE),
        location=ParameterLocation(location) if location else None,
        name=str(data.get("name") or ""),
        value=str(data.get("value") or ""),
        username=str(data.get("username") or ""),
    )


def _context(workspace_id: WorkspaceId, import_id: ToolImportId) -> str:
    return f"tool-import-auth:{workspace_id}:{import_id}"
