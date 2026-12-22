"""Validation and normalization of app settings. Pure functions."""

from collections.abc import Collection
from urllib.parse import urlsplit

from services.apps.contracts import InvalidAppSettingsError, ModelChoice
from services.providers.contracts import CUSTOM_PROVIDER_PREFIX, ModelPluginCatalog, UnknownProviderError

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


def check_model(catalog: ModelPluginCatalog, choice: ModelChoice, custom: Collection[str] = ()) -> ModelChoice:
    """Both parts set (and the provider installed, or one of the workspace's `custom` ones), or both empty."""
    provider = (choice.provider or "").strip() or None
    model = (choice.model or "").strip() or None
    if (provider is None) != (model is None):
        raise InvalidAppSettingsError("Set both the provider and the model, or neither.")
    if provider is not None and provider.startswith(CUSTOM_PROVIDER_PREFIX):
        if provider not in custom:
            raise InvalidAppSettingsError(f"Unknown provider: {provider}")
    elif provider is not None:
        try:
            catalog.get(provider)
        except UnknownProviderError as error:
            raise InvalidAppSettingsError(f"Unknown provider: {provider}") from error
    return ModelChoice(provider=provider, model=model)


def optional_text(value: str | None) -> str | None:
    return (value or "").strip() or None
