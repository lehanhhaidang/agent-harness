"""Extract, normalize, and map JWT role claims onto an app's roles.

Invariants:
- Top-level claim lookup runs before `.`-separated nested traversal, so URI claims such as
  `https://acme.example/roles` work alongside nested OIDC claims such as `realm_access.roles`.
- Booleans (`True`, `False`) are never treated as integer role claims even though `bool` subclasses `int`.
- `EXPLICIT` mode never falls back to matching `app_roles` by name.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from enums.deployments import RoleMatchMode


@dataclass(frozen=True, slots=True)
class RoleResolution[R]:
    """Resolved app roles in caller claim order without duplicates, plus unmatched claim values."""

    role_names: tuple[str, ...]
    role_ids: tuple[R, ...]
    unmatched_roles: tuple[str, ...]


def extract_role_claims(payload: Mapping[str, Any], roles_claim: str) -> tuple[str, ...]:
    """Read `roles_claim` from `payload` and return normalized, deduplicated external role strings."""
    raw = _lookup_claim(payload, roles_claim)
    if isinstance(raw, str):
        items = [part.lower() for part in raw.replace(",", " ").split() if part]
        return tuple(dict.fromkeys(items))
    if _is_plain_int(raw):
        return (str(raw),)
    if isinstance(raw, list):
        return tuple(dict.fromkeys(_normalize_list_items(raw)))
    return ()


def resolve_roles[R](
    raw_roles: Sequence[str],
    *,
    mode: RoleMatchMode,
    app_roles: Mapping[str, R],
    explicit_mappings: Mapping[str, R],
) -> RoleResolution[R]:
    """Resolve normalized `raw_roles` against `app_roles` (`DIRECT`) or `explicit_mappings` (`EXPLICIT`)."""
    names_by_id: dict[R, str] = {role_id: name for name, role_id in app_roles.items()}
    seen_ids: dict[R, str] = {}
    unmatched: list[str] = []

    for ext in raw_roles:
        matched_id = _match_one(ext, mode=mode, app_roles=app_roles, explicit=explicit_mappings, names=names_by_id)
        if matched_id is None:
            if ext not in unmatched:
                unmatched.append(ext)
            continue
        seen_ids.setdefault(matched_id, names_by_id[matched_id])

    return RoleResolution(
        role_names=tuple(seen_ids.values()),
        role_ids=tuple(seen_ids.keys()),
        unmatched_roles=tuple(unmatched),
    )


def _lookup_claim(payload: Mapping[str, Any], claim_path: str) -> Any:
    if claim_path in payload:
        return payload[claim_path]
    if "." not in claim_path:
        return None
    cursor: Any = payload
    for segment in claim_path.split("."):
        if not segment or not isinstance(cursor, Mapping) or segment not in cursor:
            return None
        cursor = cursor[segment]
    return cursor


def _is_plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _normalize_list_items(items: list[Any]) -> list[str]:
    result: list[str] = []
    for item in items:
        if isinstance(item, str):
            trimmed = item.strip().lower()
            if trimmed:
                result.append(trimmed)
        elif _is_plain_int(item):
            result.append(str(item))
    return result


def _match_one[R](
    external_role: str,
    *,
    mode: RoleMatchMode,
    app_roles: Mapping[str, R],
    explicit: Mapping[str, R],
    names: Mapping[R, str],
) -> R | None:
    if mode is RoleMatchMode.DIRECT:
        return app_roles.get(external_role)
    mapped = explicit.get(external_role)
    return mapped if mapped is not None and mapped in names else None
