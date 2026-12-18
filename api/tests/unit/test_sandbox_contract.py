"""Contract test keeping isolated `sandbox_service` constants aligned with harness configs and enums.

`sandbox_service` must never import from the harness (`.importlinter` contract `sandbox-process-boundary`),
so this test guards the duplicated ceilings, default key file, and error codes against silent drift.
"""

from configs.sandbox import SandboxSettings
from enums.sandbox import SandboxErrorCode
from sandbox_service import app as sandbox_app
from sandbox_service import key as sandbox_key
from sandbox_service import runner as sandbox_runner


def _field_le(model: type, name: str) -> float:
    for meta in model.model_fields[name].metadata:  # type: ignore[attr-defined]
        if hasattr(meta, "le"):
            return float(meta.le)
    raise AssertionError(f"Field {name} has no `le` bound")


def test_sandbox_service_bounds_match_harness_settings() -> None:
    assert SandboxSettings.model_fields["SANDBOX_KEY_FILE"].default == sandbox_key.DEFAULT_KEY_FILE
    assert _field_le(SandboxSettings, "SANDBOX_MAX_TIMEOUT_SECONDS") == sandbox_app.MAX_TIMEOUT_SECONDS
    assert _field_le(SandboxSettings, "SANDBOX_MAX_MEMORY_MB") == sandbox_app.MAX_MEMORY_MB
    assert _field_le(sandbox_app.RunRequest, "output_chars") == _field_le(SandboxSettings, "SANDBOX_MAX_OUTPUT_CHARS")


def test_sandbox_service_error_codes_match_enum() -> None:
    assert sandbox_runner.TIMEOUT == SandboxErrorCode.TIMEOUT
    assert sandbox_runner.MEMORY == SandboxErrorCode.MEMORY
    assert sandbox_runner.OUTPUT_LIMIT == SandboxErrorCode.OUTPUT_LIMIT
    assert sandbox_runner.ERROR == SandboxErrorCode.ERROR
