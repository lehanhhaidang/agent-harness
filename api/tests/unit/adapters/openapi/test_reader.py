"""Reading OpenAPI and Swagger documents (spec P3-04, items 1-3)."""

import json

import pytest

from adapters.openapi.reader import MAX_REF_DEPTH, SpecValidatorReader, default_operation_id, resolve
from enums.tools import BodyKind, ParameterLocation
from services.tools.custom_contracts import OpenApiInvalidError

SHOP_YAML = """
openapi: 3.0.3
info: {title: Shop, version: '1', description: Orders API}
servers:
  - url: 'https://{env}.shop.example.com/v1'
    variables: {env: {default: api}}
components:
  schemas:
    Order: {type: object, properties: {sku: {type: string}}, required: [sku]}
paths:
  /orders/{id}:
    parameters: [{name: id, in: path, required: true, schema: {type: string}, description: Order id}]
    get: {summary: Get an order, responses: {'200': {description: ok}}}
  /orders:
    post:
      operationId: createOrder
      description: Create an order
      requestBody: {required: true, content: {application/json: {schema: {$ref: '#/components/schemas/Order'}}}}
      responses: {'200': {description: ok}}
  /health:
    get:
      operationId: health
      security: []
      x-openai-isConsequential: false
      responses: {'200': {description: ok}}
  /upload:
    post:
      requestBody: {content: {multipart/form-data: {schema: {type: object}}}}
      responses: {'200': {description: ok}}
  /prefs:
    get:
      parameters: [{name: session, in: cookie, schema: {type: string}}]
      responses: {'200': {description: ok}}
"""

SWAGGER = {
    "swagger": "2.0",
    "info": {"title": "Legacy", "version": "1"},
    "host": "legacy.example.com",
    "basePath": "/api",
    "schemes": ["http", "https"],
    "definitions": {"Pet": {"type": "object", "properties": {"name": {"type": "string"}}}},
    "paths": {
        "/pets": {
            "post": {
                "operationId": "addPet",
                "description": "Add a pet",
                "parameters": [
                    {"in": "body", "name": "pet", "required": True, "schema": {"$ref": "#/definitions/Pet"}}
                ],
                "responses": {"200": {"description": "ok"}},
            },
            "get": {
                "operationId": "findPets",
                "summary": "Find pets",
                "parameters": [{"in": "query", "name": "limit", "type": "integer", "maximum": 50}],
                "responses": {"200": {"description": "ok"}},
            },
        },
        "/login": {
            "post": {
                "operationId": "login",
                "description": "Log in",
                "consumes": ["application/x-www-form-urlencoded"],
                "parameters": [{"in": "formData", "name": "user", "type": "string", "required": True}],
                "responses": {"200": {"description": "ok"}},
            }
        },
        "/files": {
            "post": {
                "operationId": "upload",
                "description": "Upload",
                "consumes": ["multipart/form-data"],
                "parameters": [{"in": "formData", "name": "file", "type": "file"}],
                "responses": {"200": {"description": "ok"}},
            }
        },
    },
}


def ops(api):
    return {o.operation_id: o for o in api.operations}


def test_reads_openapi_3_yaml_with_servers_refs_and_bodies() -> None:
    api = SpecValidatorReader().read(SHOP_YAML)

    assert (api.title, api.description, api.server_url) == ("Shop", "Orders API", "https://api.shop.example.com/v1")
    found = ops(api)
    assert set(found) == {"get_orders_by_id", "createOrder", "health"}
    get = found["get_orders_by_id"]
    assert (get.method, get.path, get.description) == ("GET", "/orders/{id}", "Get an order")
    assert get.locations == {"id": ParameterLocation.PATH}
    assert get.parameters["required"] == ["id"]
    assert get.parameters["properties"]["id"]["description"] == "Order id"
    assert (get.hints.read_only, get.hints.destructive) == (True, False)
    create = found["createOrder"]
    assert create.body is BodyKind.JSON
    assert create.parameters["properties"]["body"]["required"] == ["sku"]
    assert (create.hints.read_only, create.hints.destructive) == (False, True)


def test_security_empty_marks_public_and_the_consequential_flag_sets_the_hint() -> None:
    health = ops(SpecValidatorReader().read(SHOP_YAML))["health"]

    assert health.public
    assert health.hints.read_only


def test_unsupported_operations_are_skipped_with_warnings() -> None:
    api = SpecValidatorReader().read(SHOP_YAML)

    assert any("Skipped POST /upload" in w and "multipart" in w for w in api.warnings)
    assert any("Skipped GET /prefs" in w and "cookie" in w for w in api.warnings)


def test_reads_swagger_2_directly() -> None:
    api = SpecValidatorReader().read(json.dumps(SWAGGER))

    assert api.server_url == "https://legacy.example.com/api"
    found = ops(api)
    assert set(found) == {"addPet", "findPets", "login"}
    assert found["addPet"].body is BodyKind.JSON
    assert found["addPet"].parameters["properties"]["body"]["properties"]["name"] == {"type": "string"}
    assert found["findPets"].parameters["properties"]["limit"] == {"type": "integer", "maximum": 50}
    assert found["login"].body is BodyKind.FORM
    assert any("upload" in w.lower() for w in api.warnings)


def test_reads_openapi_3_1_json() -> None:
    document = {
        "openapi": "3.1.0",
        "info": {"title": "T", "version": "1"},
        "paths": {
            "/ping": {
                "get": {"operationId": "ping", "description": "Ping", "responses": {"200": {"description": "ok"}}}
            }
        },
    }

    api = SpecValidatorReader().read(json.dumps(document))

    assert [o.operation_id for o in api.operations] == ["ping"]
    assert api.server_url is None


@pytest.mark.parametrize(
    "ref",
    ["http://169.254.169.254/latest", "https://evil.example.com/schema.json", "other.yaml#/Pet", "file:///etc/passwd"],
)
def test_external_refs_are_refused_before_anything_is_fetched(ref) -> None:
    document = json.loads(json.dumps(SWAGGER))
    document["paths"]["/pets"]["post"]["parameters"][0]["schema"] = {"$ref": ref}

    with pytest.raises(OpenApiInvalidError) as caught:
        SpecValidatorReader().read(json.dumps(document))

    assert "External $ref" in caught.value.message


@pytest.mark.parametrize("text", ["not: [valid", "[1, 2]", '{"openapi": "4.0.0"}', '{"openapi": "3.0.3", "info": {}}'])
def test_invalid_documents_are_refused_with_messages(text) -> None:
    with pytest.raises(OpenApiInvalidError) as caught:
        SpecValidatorReader().read(text)

    assert caught.value.messages


def test_reference_cycles_stop_as_an_open_object() -> None:
    root = {
        "components": {
            "schemas": {"Node": {"type": "object", "properties": {"child": {"$ref": "#/components/schemas/Node"}}}}
        }
    }

    resolved = resolve({"$ref": "#/components/schemas/Node"}, root)

    node = resolved
    for _ in range(MAX_REF_DEPTH - 1):
        node = node["properties"]["child"]
    assert node["properties"]["child"] == {"type": "object"}


def test_default_operation_ids_and_duplicates() -> None:
    document = {
        "openapi": "3.0.3",
        "info": {"title": "T", "version": "1"},
        "paths": {
            "/a": {"get": {"description": "A", "responses": {"200": {"description": "ok"}}}},
            "/b": {"get": {"operationId": "get_a", "description": "B", "responses": {"200": {"description": "ok"}}}},
        },
    }

    api = SpecValidatorReader().read(json.dumps(document))

    assert [o.operation_id for o in api.operations] == ["get_a", "get_a_2"]
    assert any("renamed" in w for w in api.warnings)
    assert default_operation_id("GET", "/orders/{id}") == "get_orders_by_id"
    assert default_operation_id("delete", "/users/{user-id}/keys") == "delete_users_by_user_id_keys"


def test_fingerprints_change_with_the_description() -> None:
    first = SpecValidatorReader().read(SHOP_YAML)
    second = SpecValidatorReader().read(SHOP_YAML.replace("Get an order", "Fetch one order"))

    assert ops(first)["get_orders_by_id"].fingerprint != ops(second)["get_orders_by_id"].fingerprint
    assert ops(first)["createOrder"].fingerprint == ops(second)["createOrder"].fingerprint
