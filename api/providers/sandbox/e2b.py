"""E2B: full Python with packages in a microVM of E2B's cloud (spec P3-05, item 1).

E2B's SDK brings its own HTTP stack and cannot take our guarded client, so this plugin only ever calls E2B's
fixed cloud address; a self-hosted E2B URL is not offered. Each run creates a sandbox and kills it afterwards,
and the sandbox also ends by itself shortly after the time limit if that call is lost.
"""

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
from e2b.exceptions import (
    AuthenticationException,
    RateLimitException,
    SandboxException,
    ServiceBusyException,
    TimeoutException,
)
from e2b_code_interpreter import Sandbox
from e2b_code_interpreter.models import OutputMessage

from enums.providers import FieldType, ProviderErrorKind
from enums.sandbox import SandboxErrorCode
from providers.sandbox.monty import checked
from services.providers.contracts import ConnectionCheck, CredentialValues, FormField
from services.sandbox.contracts import RunResult, SandboxLimits, SandboxManifest, SandboxRun

logger = logging.getLogger(__name__)

DOMAIN = "e2b.app"
REQUEST_TIMEOUT_SECONDS = 15.0
KILL_TIMEOUT_SECONDS = 5.0
LIFETIME_SLACK_SECONDS = 30
"""How long past the run's time limit the sandbox may live if it is never killed."""
MANIFEST = SandboxManifest(
    name="e2b",
    label="E2B",
    description="Full Python with common data packages, in a microVM of E2B's cloud. The code and its output leave "
    "your server. Needs an E2B API key.",
    credential_schema=(
        FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True, placeholder="e2b_…"),
    ),
    supports_internet=True,
    model_note="It is full Python with common data packages such as pandas and numpy.",
    limits_memory=False,
)


class _OutputLimitError(Exception):
    pass


class _Output:
    def __init__(self, limit: int) -> None:
        self._left = limit
        self.stdout = ""
        self.stderr = ""

    def out(self, message: OutputMessage) -> None:
        self.stdout += self._taken(message.line)

    def err(self, message: OutputMessage) -> None:
        self.stderr += self._taken(message.line)

    def _taken(self, text: str) -> str:
        if len(text) > self._left:
            raise _OutputLimitError
        self._left -= len(text)
        return text


class E2BSandbox:
    def __init__(self, proxy_url: str | None = None, create: Callable[..., Any] = Sandbox.create) -> None:
        """`proxy_url` is the operator's egress proxy."""
        self._proxy_url = proxy_url
        self._create = create

    @property
    def manifest(self) -> SandboxManifest:
        return MANIFEST

    def run(self, run: SandboxRun) -> RunResult:
        return self._run(run)[0]

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        result, kind = self._run(SandboxRun("print(1 + 1)", SandboxLimits(), credentials))
        if kind is not None:
            return ConnectionCheck(ok=False, error_kind=kind, message=result.stderr)
        return checked(result)

    def _run(self, run: SandboxRun) -> tuple[RunResult, ProviderErrorKind | None]:
        try:
            sandbox = self._create(
                timeout=run.limits.timeout_seconds + LIFETIME_SLACK_SECONDS,
                allow_internet_access=run.internet_access,
                api_key=run.credentials.get("api_key", ""),
                domain=DOMAIN,
                request_timeout=REQUEST_TIMEOUT_SECONDS,
                proxy=self._proxy_url,
            )
        except (SandboxException, AuthenticationException, ServiceBusyException, httpx.HTTPError) as error:
            return _unavailable(error)
        try:
            return _executed(sandbox, run), None
        except (SandboxException, AuthenticationException, ServiceBusyException, httpx.HTTPError) as error:
            return _unavailable(error)
        finally:
            _kill(sandbox)


def _executed(sandbox: Any, run: SandboxRun) -> RunResult:
    output = _Output(run.limits.output_chars)
    started = time.monotonic()
    result, code = "", None
    try:
        execution = sandbox.run_code(
            run.code, on_stdout=output.out, on_stderr=output.err, timeout=run.limits.timeout_seconds
        )
        result = (execution.text or "")[: run.limits.output_chars]
        if execution.error is not None:
            code = SandboxErrorCode.ERROR
            output.stderr += f"{execution.error.traceback}"
    except _OutputLimitError:
        code = SandboxErrorCode.OUTPUT_LIMIT
    except TimeoutException:
        code = SandboxErrorCode.TIMEOUT
    return RunResult(
        stdout=output.stdout,
        stderr=output.stderr[: run.limits.output_chars],
        result=result,
        error_code=code,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _kill(sandbox: Any) -> None:
    try:
        sandbox.kill(request_timeout=KILL_TIMEOUT_SECONDS)
    except (SandboxException, AuthenticationException, ServiceBusyException, httpx.HTTPError):
        logger.warning("An E2B sandbox could not be killed; it ends by itself at its time limit")


def _unavailable(error: Exception) -> tuple[RunResult, ProviderErrorKind]:
    kind, reason = ProviderErrorKind.UNAVAILABLE, "It could not be reached."
    if isinstance(error, AuthenticationException):
        kind, reason = ProviderErrorKind.AUTH, "It rejected the API key."
    elif isinstance(error, RateLimitException):
        kind, reason = ProviderErrorKind.RATE_LIMIT, "It is rate limiting requests."
    logger.warning("E2B could not run code: %s", type(error).__name__)
    text = f"The code sandbox is unavailable. {reason}"
    return RunResult(stderr=text, error_code=SandboxErrorCode.UNAVAILABLE), kind
