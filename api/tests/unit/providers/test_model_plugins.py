"""Model plugins: catalog rules, error classification, and offline connection checks."""

import pytest
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError

from enums.providers import ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from providers.model.base import classify_model_error
from providers.model.openai import OpenAIModelPlugin
from providers.registry import PluginCatalog, builtin_model_plugins
from services.providers.contracts import UnknownProviderError

OUTBOUND = GuardedOutboundHttp(OutboundPolicy())


def http_error(status: int, code: str | None = None) -> ModelHTTPError:
    return ModelHTTPError(status_code=status, model_name="m", provider_error_code=code)


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (http_error(401), ProviderErrorKind.AUTH),
        (http_error(403), ProviderErrorKind.AUTH),
        (http_error(402), ProviderErrorKind.QUOTA),
        (http_error(429), ProviderErrorKind.RATE_LIMIT),
        (http_error(429, "insufficient_quota"), ProviderErrorKind.QUOTA),
        (http_error(404), ProviderErrorKind.INVALID_REQUEST),
        (http_error(503), ProviderErrorKind.UNAVAILABLE),
        (ModelAPIError(model_name="m", message="connection reset"), ProviderErrorKind.UNAVAILABLE),
    ],
)
def test_provider_failures_map_to_categories(error: Exception, kind: ProviderErrorKind) -> None:
    assert classify_model_error(error) is kind


def test_builtin_plugins_have_unique_names_and_a_required_api_key() -> None:
    catalog = PluginCatalog(builtin_model_plugins(OUTBOUND))

    assert sorted(p.manifest.name for p in catalog.all()) == ["anthropic", "openai", "openrouter"]
    for plugin in catalog.all():
        api_key = next(f for f in plugin.manifest.credential_schema if f.name == "api_key")
        assert api_key.required


def test_catalog_rejects_duplicates_and_unknown_names() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        PluginCatalog([OpenAIModelPlugin(OUTBOUND), OpenAIModelPlugin(OUTBOUND)])
    with pytest.raises(UnknownProviderError):
        PluginCatalog([]).get("openai")


@pytest.mark.parametrize(
    "base_url",
    [
        "http://127.0.0.1/v1",
        "http://169.254.169.254/latest/meta-data",
        "http://[::ffff:127.0.0.1]/v1",
        "http://10.0.0.5/v1",
        "http://localhost/v1",
    ],
)
def test_base_url_on_an_internal_address_is_blocked_without_raising(base_url: str) -> None:
    plugin = OpenAIModelPlugin(OUTBOUND)

    result = plugin.check_connection({"api_key": "sk-test", "base_url": base_url}, "any-model")

    assert (result.ok, result.error_kind) == (False, ProviderErrorKind.BLOCKED_ADDRESS)


def test_unreachable_allowed_endpoint_reports_unavailable_without_raising() -> None:
    lan = GuardedOutboundHttp(OutboundPolicy(allowed_networks=("127.0.0.0/8",), allowed_ports=frozenset({9})))

    result = OpenAIModelPlugin(lan).check_connection(
        {"api_key": "sk-test", "base_url": "http://127.0.0.1:9/v1"}, "any-model"
    )

    assert (result.ok, result.error_kind) == (False, ProviderErrorKind.UNAVAILABLE)


def test_empty_model_id_is_an_invalid_request() -> None:
    result = OpenAIModelPlugin(OUTBOUND).check_connection({"api_key": "sk-test"}, "")

    assert result.error_kind is ProviderErrorKind.INVALID_REQUEST
