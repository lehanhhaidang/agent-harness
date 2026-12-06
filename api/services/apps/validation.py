"""Validation and normalization of app settings. Pure functions."""

import re
from urllib.parse import urlsplit

from services.apps.contracts import InvalidAppSettingsError, ModelChoice
from services.providers.contracts import ModelPluginCatalog, UnknownProviderError

ROLE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
CLAIM_NAME = re.compile(r"^[A-Za-z0-9_.:/-]{1,255}$")
ALLOWED_SCHEMES = frozenset({"http", "https"})


def normalize_origin(origin: str) -> str:
    """`scheme://host[:port]` in lower case. Raises `InvalidAppSettingsError` for anything with a path or query."""
    parts = urlsplit(origin.strip())
    has_extra = parts.path not in {"", "/"} or parts.query or parts.fragment or parts.username
    if parts.scheme not in ALLOWED_SCHEMES or not parts.hostname or has_extra:
        raise InvalidAppSettingsError(f"Not an origin: {origin!r}. Use scheme://host[:port].")
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname.lower()}{port}"


def normalize_origins(origins: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(normalize_origin(origin) for origin in origins if origin.strip()))


def check_role_name(name: str) -> str:
    normalized = name.strip().lower()
    if not ROLE_NAME.match(normalized):
        raise InvalidAppSettingsError("Role names use a-z, 0-9, '-' and '_' (up to 64 characters).")
    return normalized


def check_claim_name(name: str) -> str:
    if not CLAIM_NAME.match(name.strip()):
        raise InvalidAppSettingsError("The roles claim must be a JWT claim name.")
    return name.strip()


def check_model(catalog: ModelPluginCatalog, choice: ModelChoice) -> ModelChoice:
    """Both parts set (and the provider installed), or both empty."""
    provider = (choice.provider or "").strip() or None
    model = (choice.model or "").strip() or None
    if (provider is None) != (model is None):
        raise InvalidAppSettingsError("Set both the provider and the model, or neither.")
    if provider is not None:
        try:
            catalog.get(provider)
        except UnknownProviderError as error:
            raise InvalidAppSettingsError(f"Unknown provider: {provider}") from error
    return ModelChoice(provider=provider, model=model)


def optional_text(value: str | None) -> str | None:
    return (value or "").strip() or None
