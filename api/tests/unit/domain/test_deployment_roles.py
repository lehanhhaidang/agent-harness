"""Unit tests for claim extraction, normalization, and direct vs explicit role resolution."""

from uuid import uuid4

from domain.deployments.roles import extract_role_claims, resolve_roles
from enums.deployments import RoleMatchMode
from libs.caller import RoleId


def test_extracts_flat_scalar_integer_and_mixed_list_claims_ignoring_booleans() -> None:
    assert extract_role_claims({"roles": ["  VIP ", 2, True, False, None, "vip"]}, "roles") == ("vip", "2")
    assert extract_role_claims({"roles": 42}, "roles") == ("42",)
    assert extract_role_claims({"roles": True}, "roles") == ()
    assert extract_role_claims({"roles": "  VIP, Customer  staff "}, "roles") == ("vip", "customer", "staff")


def test_extracts_flat_uri_claims_before_nested_dot_paths() -> None:
    auth0_payload = {"https://acme.example/roles": ["Support Agent", "VIP"]}
    keycloak_payload = {"realm_access": {"roles": ["Employee", "HR"]}}

    assert extract_role_claims(auth0_payload, "https://acme.example/roles") == ("support agent", "vip")
    assert extract_role_claims(keycloak_payload, "realm_access.roles") == ("employee", "hr")
    assert extract_role_claims({"realm_access": "not-a-dict"}, "realm_access.roles") == ()


def test_direct_and_explicit_modes_never_mix_implicitly() -> None:
    admin_id, emp_id = RoleId(uuid4()), RoleId(uuid4())
    app_roles = {"admin": admin_id, "employee": emp_id}
    explicit = {"role_staff": emp_id, "10": emp_id}

    direct = resolve_roles(
        ("admin", "role_staff", "employee"),
        mode=RoleMatchMode.DIRECT,
        app_roles=app_roles,
        explicit_mappings=explicit,
    )
    assert direct.role_names == ("admin", "employee")
    assert direct.role_ids == (admin_id, emp_id)
    assert direct.unmatched_roles == ("role_staff",)

    mapped = resolve_roles(
        ("admin", "role_staff", "10", "guest"),
        mode=RoleMatchMode.EXPLICIT,
        app_roles=app_roles,
        explicit_mappings=explicit,
    )
    assert mapped.role_names == ("employee",)
    assert mapped.role_ids == (emp_id,)
    assert mapped.unmatched_roles == ("admin", "guest")
