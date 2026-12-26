"""Custom tool rules (spec P3-04, items 1, 4-6, 8): preview, save, update, HTTP tools, and the registry."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from adapters.openapi.reader import SpecValidatorReader
from enums.accounts import WorkspaceRole
from enums.tools import ApiAuthType, ParameterLocation, ToolSource
from libs.caller import AccountId, AdminCaller, WorkspaceId
from providers.registry import ToolCatalog
from services.chat.contracts import ToolCall
from services.providers.contracts import SecretNeededForNewAddressError
from services.providers.credentials import mask_secret
from services.tools.contracts import UnknownToolError
from services.tools.custom import CustomToolLimits, CustomToolService, DocumentSource, SaveHttpTool, SaveImport
from services.tools.custom_contracts import (
    ApiAuth,
    HttpToolForm,
    HttpToolInvalidError,
    HttpToolParameter,
    InvalidAuthError,
    OpenApiNoOperationsError,
    OpenApiTooLargeError,
    OpenApiTooManyOperationsError,
    ToolImportNotFoundError,
    ToolNameTakenError,
    ToolUrlBlockedError,
)
from services.tools.service import ToolService
from tests.fakes.providers import InMemoryCredentialStore
from tests.fakes.tools import AllowAll, FixedFetcher, InMemoryToolImportStore, RecordingCaller, context


def document(*operations: tuple[str, str, str], extra_parameter: dict | None = None) -> str:
    paths: dict = {}
    for operation_id, method, path in operations:
        spec: dict = {
            "operationId": operation_id,
            "description": f"Do {operation_id}",
            "responses": {"200": {"description": "ok"}},
        }
        if extra_parameter:
            spec["parameters"] = [extra_parameter]
        paths.setdefault(path, {})[method] = spec
    return json.dumps(
        {
            "openapi": "3.0.3",
            "info": {"title": "Shop", "version": "1"},
            "servers": [{"url": "https://api.shop.example.com"}],
            "paths": paths,
        }
    )


SHOP = document(("getOrder", "get", "/orders"), ("cancelOrder", "post", "/orders/cancel"))
KEY = ApiAuth(ApiAuthType.API_KEY, ParameterLocation.HEADER, "X-Api-Key", "shop-key-1234567890")


def admin(workspace_id: WorkspaceId | None = None) -> AdminCaller:
    return AdminCaller(
        account_id=AccountId(uuid4()), workspace_id=workspace_id or WorkspaceId(uuid4()), role=WorkspaceRole.ADMIN
    )


@pytest.fixture
def parts():
    return {
        "store": InMemoryToolImportStore(),
        "fetcher": FixedFetcher(SHOP),
        "addresses": AllowAll("10.0.0.1"),
        "caller": RecordingCaller(),
    }


@pytest.fixture
def service(parts) -> CustomToolService:
    return CustomToolService(
        reader=SpecValidatorReader(),
        cipher=AesGcmCredentialCipher(b"c" * 32),
        new_id=uuid4,
        limits=CustomToolLimits(max_document_bytes=50_000, max_operations=5),
        **parts,
    )


def save(operations: tuple[str, ...] = ("getOrder",), auth: ApiAuth | None = KEY, **overrides) -> SaveImport:
    base = SaveImport(
        name="Shop API",
        source=DocumentSource(text=SHOP),
        server_url="https://api.shop.example.com/",
        operation_ids=operations,
        auth=auth,
    )
    return replace(base, **overrides)


def test_preview_lists_tool_names_and_saves_nothing(service, parts) -> None:
    preview = service.preview(admin(), "Shop API", DocumentSource(text=SHOP))

    assert preview.tool_names == {"getOrder": "shop_api__getOrder", "cancelOrder": "shop_api__cancelOrder"}
    assert parts["store"].rows == {}


def test_preview_by_url_checks_the_address_and_fetches_through_the_fetcher(service, parts) -> None:
    service.preview(admin(), "Shop", DocumentSource(url="https://docs.shop.example.com/openapi.json"))

    assert parts["fetcher"].fetched == ["https://docs.shop.example.com/openapi.json"]
    with pytest.raises(ToolUrlBlockedError):
        service.preview(admin(), "Shop", DocumentSource(url="http://10.0.0.1/openapi.json"))


def test_saving_keeps_chosen_operations_and_encrypts_auth(service, parts) -> None:
    caller = admin()

    record = service.create_import(caller, save())

    assert [o.operation_id for o in record.operations] == ["getOrder"]
    assert record.server_url == "https://api.shop.example.com"
    assert KEY.value not in (record.encrypted_auth or "")
    _, secrets = service.get_import(caller, record.id)
    assert secrets.auth.value == mask_secret(KEY.value)
    assert [t.name for t in service.tools(caller.workspace_id)] == ["shop_api__getOrder"]


def test_a_parameter_named_like_the_auth_header_is_hidden_from_the_model(service, parts) -> None:
    parts["fetcher"].text = ""
    text = document(
        ("getOrder", "get", "/orders"),
        extra_parameter={"name": "X-Api-Key", "in": "header", "schema": {"type": "string"}},
    )

    record = service.create_import(admin(), save(source=DocumentSource(text=text)))

    [operation] = record.operations
    assert "X-Api-Key" not in operation.parameters["properties"]
    assert "X-Api-Key" not in operation.locations


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"operation_ids": ("nope",)}, OpenApiNoOperationsError),
        ({"server_url": "http://10.0.0.1"}, ToolUrlBlockedError),
        ({"auth": ApiAuth(ApiAuthType.BEARER)}, InvalidAuthError),
        ({"name": "HTTP"}, ToolNameTakenError),
        ({"source": DocumentSource(text="x" * 60_000)}, OpenApiTooLargeError),
    ],
)
def test_save_refusals(service, overrides, error) -> None:
    with pytest.raises(error):
        service.create_import(admin(), save(**overrides))


def test_too_many_operations_are_refused(service) -> None:
    many = document(*[(f"op{n}", "get", f"/p{n}") for n in range(6)])

    with pytest.raises(OpenApiTooManyOperationsError):
        service.create_import(
            admin(), save(source=DocumentSource(text=many), operation_ids=tuple(f"op{n}" for n in range(6)))
        )


def test_the_same_name_twice_in_a_workspace_is_taken(service) -> None:
    caller = admin()
    service.create_import(caller, save())

    with pytest.raises(ToolNameTakenError):
        service.create_import(caller, save())
    service.create_import(admin(), save())


def test_update_preview_diffs_and_saving_keeps_masked_auth(service) -> None:
    caller = admin()
    record = service.create_import(caller, save(("getOrder", "cancelOrder")))
    changed = document(("getOrder", "get", "/orders/all"), ("refund", "post", "/refunds"))

    diff = service.preview_update(caller, record.id, DocumentSource(text=changed))

    assert [o.operation_id for o in diff.added] == ["refund"]
    assert [o.operation_id for o in diff.changed] == ["getOrder"]
    assert diff.removed == ("cancelOrder",)
    masked_key = ApiAuth(ApiAuthType.API_KEY, ParameterLocation.HEADER, "X-Api-Key", mask_secret(KEY.value))
    updated = service.update_import(
        caller, record.id, save(("getOrder",), auth=masked_key, source=DocumentSource(text=changed))
    )
    assert [o.path for o in updated.operations] == ["/orders/all"]
    tool = service.run_tool("shop_api__getOrder", context(workspace_id=caller.workspace_id))
    assert tool is not None
    tool.invoke(ToolCall(call_id="c1", arguments={}))
    assert service.caller.calls[0][0].auth.value == KEY.value


def test_imports_stay_in_their_workspace(service) -> None:
    record = service.create_import(admin(), save())

    with pytest.raises(ToolImportNotFoundError):
        service.get_import(admin(), record.id)
    assert service.run_tool("shop_api__getOrder", context()) is None


WEATHER = HttpToolForm(
    name="Weather",
    description="Current weather for a city.",
    method="GET",
    url="https://weather.example.com/v1/{city}/now?units={units}&v=2",
    parameters=(
        HttpToolParameter("city", "string", "City name", required=True, location="path"),
        HttpToolParameter("units", "string", "metric or imperial", location="query"),
    ),
    headers={"X-Team-Key": "team-secret-12345"},
)


def test_an_http_tool_is_a_one_operation_import_with_fixed_query_and_secret_headers(service) -> None:
    caller = admin()

    record = service.create_http_tool(caller, SaveHttpTool(form=WEATHER, auth=None))

    assert (record.source, record.identifier, record.server_url) == (
        ToolSource.HTTP,
        "http__weather",
        "https://weather.example.com",
    )
    [operation] = record.operations
    assert set(operation.parameters["properties"]) == {"city", "units"}
    assert "team-secret" not in json.dumps(record.http_form)
    _, secrets = service.get_import(caller, record.id)
    assert secrets.headers == {"X-Team-Key": mask_secret("team-secret-12345")}
    tool = service.run_tool("http__weather", context(workspace_id=caller.workspace_id))
    assert tool is not None
    tool.invoke(ToolCall(call_id="c1", arguments={"city": "Hanoi"}))
    target = service.caller.calls[0][0]
    assert (dict(target.fixed_query), dict(target.fixed_headers)) == ({"v": "2"}, {"X-Team-Key": "team-secret-12345"})


def test_updating_an_http_tool_keeps_masked_header_values(service) -> None:
    caller = admin()
    record = service.create_http_tool(caller, SaveHttpTool(form=WEATHER, auth=None))
    echoed = replace(WEATHER, description="Weather now.", headers={"X-Team-Key": mask_secret("team-secret-12345")})

    service.update_http_tool(caller, record.id, SaveHttpTool(form=echoed, auth=None))

    _, secrets = service.get_import(caller, record.id)
    tool = service.run_tool("http__weather", context(workspace_id=caller.workspace_id))
    assert tool is not None
    tool.invoke(ToolCall(call_id="c1", arguments={"city": "Hue"}))
    assert service.caller.calls[0][0].fixed_headers["X-Team-Key"] == "team-secret-12345"
    assert secrets.headers["X-Team-Key"] != "team-secret-12345"


@pytest.mark.parametrize(
    "form",
    [
        HttpToolForm("W", "d", "GET", "https://w.example.com/{city}", ()),
        HttpToolForm(
            "W", "d", "GET", "https://w.example.com/now", (HttpToolParameter("city", "string", location="path"),)
        ),
        HttpToolForm(
            "W",
            "d",
            "GET",
            "https://w.example.com/now?q={city}",
            (HttpToolParameter("city", "string", location="query"),),
        ),
        HttpToolForm("W", "d", "TRACE", "https://w.example.com/now", ()),
        HttpToolForm("W", "", "GET", "https://w.example.com/now", ()),
        HttpToolForm("W", "d", "GET", "ftp://w.example.com/now", ()),
    ],
)
def test_invalid_http_tool_forms_are_refused(service, form) -> None:
    with pytest.raises(HttpToolInvalidError):
        service.create_http_tool(admin(), SaveHttpTool(form=form, auth=None))


def test_an_http_tool_on_a_blocked_address_is_refused(service) -> None:
    form = HttpToolForm("Internal", "d", "GET", "http://10.0.0.1/now", ())

    with pytest.raises(ToolUrlBlockedError):
        service.create_http_tool(admin(), SaveHttpTool(form=form, auth=None))


def test_body_parameters_become_a_closed_json_object(service) -> None:
    form = HttpToolForm(
        "Ticket",
        "Open a ticket.",
        "POST",
        "https://help.example.com/tickets",
        (
            HttpToolParameter("title", "string", required=True, location="body"),
            HttpToolParameter("urgent", "boolean", location="body"),
        ),
    )

    [operation] = service.create_http_tool(admin(), SaveHttpTool(form=form, auth=None)).operations

    body = operation.parameters["properties"]["body"]
    assert body == {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": ""},
            "urgent": {"type": "boolean", "description": ""},
        },
        "additionalProperties": False,
        "required": ["title"],
    }


def test_the_registry_falls_back_to_custom_tools(service) -> None:
    caller = admin()
    service.create_import(caller, save())
    registry = ToolService(
        catalog=ToolCatalog([]),
        store=InMemoryCredentialStore(),
        cipher=AesGcmCredentialCipher(b"t" * 32),
        custom=(service,),
    )
    ctx = context(workspace_id=caller.workspace_id)

    tool = registry.run_tool("shop_api__getOrder", {}, ctx)

    assert tool.description.startswith("Do getOrder")
    assert [d.name for d in registry.definitions(caller.workspace_id)] == ["shop_api__getOrder"]
    with pytest.raises(UnknownToolError):
        registry.run_tool("shop_api__nope", {}, ctx)


@pytest.mark.parametrize("auth", [None, replace(KEY, value=mask_secret(KEY.value))], ids=["left out", "masked"])
def test_the_stored_auth_of_an_import_is_not_sent_to_a_new_server(service, auth) -> None:
    caller = admin()
    record = service.create_import(caller, save())

    with pytest.raises(SecretNeededForNewAddressError):
        service.update_import(caller, record.id, save(auth=auth, server_url="https://elsewhere.example.com"))

    moved = service.update_import(caller, record.id, save(auth=KEY, server_url="https://elsewhere.example.com"))
    assert moved.server_url == "https://elsewhere.example.com"


def test_an_http_tool_keeps_its_secrets_on_the_same_server_only(service) -> None:
    caller = admin()
    record = service.create_http_tool(caller, SaveHttpTool(form=WEATHER, auth=None))
    echoed = replace(WEATHER, headers={"X-Team-Key": mask_secret("team-secret-12345")})
    path = replace(echoed, url=WEATHER.url.replace("/v1/", "/v2/"))
    moved = replace(echoed, url=WEATHER.url.replace("weather.", "elsewhere."))

    service.update_http_tool(caller, record.id, SaveHttpTool(form=path, auth=None))
    with pytest.raises(SecretNeededForNewAddressError):
        service.update_http_tool(caller, record.id, SaveHttpTool(form=moved, auth=None))

    entered = replace(moved, headers={"X-Team-Key": "another-secret-678"})
    assert service.update_http_tool(caller, record.id, SaveHttpTool(form=entered, auth=None)).server_url == (
        "https://elsewhere.example.com"
    )
