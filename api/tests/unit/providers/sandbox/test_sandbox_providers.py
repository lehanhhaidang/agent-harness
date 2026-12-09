"""The Monty client and the E2B plugin (spec P3-05, items 1, 5, and 7). No call leaves the machine."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from e2b.exceptions import AuthenticationException, RateLimitException, SandboxException, TimeoutException

from enums.providers import ProviderErrorKind
from enums.sandbox import SandboxErrorCode
from providers.sandbox.e2b import E2BSandbox
from providers.sandbox.monty import MontySandbox
from services.sandbox.contracts import SandboxLimits, SandboxRun

URL = "http://sandbox:8090"
RUN = SandboxRun("print(1)", SandboxLimits(5, 128, 20), {"api_key": "e2b_key"})
ANSWER = {"stdout": "2\n", "stderr": "", "result": "", "error_code": None, "duration_ms": 3}


def monty(tmp_path: Path, status: int = 200, body: object = ANSWER) -> tuple[MontySandbox, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    (tmp_path / "key").write_text("shared-key\n", encoding="utf-8")
    return MontySandbox(URL, None, tmp_path / "key", httpx.MockTransport(answer)), seen


def test_monty_sends_the_limits_with_the_shared_key(tmp_path) -> None:
    sandbox, seen = monty(tmp_path)

    result = sandbox.run(RUN)

    assert (result.stdout, result.error_code) == ("2\n", None)
    assert seen[0].headers["authorization"] == "Bearer shared-key"
    assert json.loads(seen[0].content) == {
        "code": "print(1)",
        "timeout_seconds": 5,
        "memory_mb": 128,
        "output_chars": 20,
    }
    assert sandbox.check_connection({}).ok


def test_monty_is_unavailable_without_a_service_key_or_usable_answer(tmp_path) -> None:
    unset = MontySandbox(None, None, tmp_path / "none")
    no_key = MontySandbox(URL, None, tmp_path / "none")
    broken = [monty(tmp_path, status)[0] for status in (401, 500, 503)]
    odd, _ = monty(tmp_path, body={"unexpected": True})

    for sandbox in (unset, no_key, odd, *broken):
        assert sandbox.run(RUN).error_code is SandboxErrorCode.UNAVAILABLE
        assert not sandbox.check_connection({}).ok


class FakeMicroVM:
    def __init__(
        self,
        *,
        printed: tuple[str, ...] = (),
        error: Exception | None = None,
        text: str | None = None,
        failure: Any = None,
    ) -> None:
        self.printed, self.error = printed, error
        self.execution = SimpleNamespace(text=text, error=failure)
        self.killed = 0
        self.timeout: float | None = None

    def run_code(self, code: str, *, on_stdout: Any, on_stderr: Any, timeout: float) -> Any:
        self.timeout = timeout
        for line in self.printed:
            on_stdout(SimpleNamespace(line=line))
        if self.error is not None:
            raise self.error
        return self.execution

    def kill(self, **_options: Any) -> None:
        self.killed += 1


def e2b(vm: FakeMicroVM | Exception) -> tuple[E2BSandbox, list[dict[str, Any]]]:
    created: list[dict[str, Any]] = []

    def create(**options: Any) -> FakeMicroVM:
        created.append(options)
        if isinstance(vm, Exception):
            raise vm
        return vm

    return E2BSandbox(None, create), created


def test_e2b_runs_in_a_fresh_microvm_without_internet_and_kills_it() -> None:
    vm = FakeMicroVM(printed=("2\n",), text="4")
    sandbox, created = e2b(vm)

    result = sandbox.run(RUN)

    assert (result.stdout, result.result, result.error_code) == ("2\n", "4", None)
    [options] = created
    assert (options["allow_internet_access"], options["domain"], options["api_key"]) == (False, "e2b.app", "e2b_key")
    assert (vm.timeout, options["timeout"], vm.killed) == (5, 35, 1)


@pytest.mark.parametrize(
    ("vm", "code"),
    [
        (FakeMicroVM(printed=("x" * 15, "y" * 15)), SandboxErrorCode.OUTPUT_LIMIT),
        (FakeMicroVM(error=TimeoutException("slow")), SandboxErrorCode.TIMEOUT),
        (FakeMicroVM(failure=SimpleNamespace(traceback="NameError: x")), SandboxErrorCode.ERROR),
    ],
)
def test_e2b_limits_and_failures_still_kill_the_microvm(vm, code) -> None:
    result = e2b(vm)[0].run(RUN)

    assert result.error_code is code
    assert vm.killed == 1


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (AuthenticationException("bad key e2b_key"), ProviderErrorKind.AUTH),
        (RateLimitException("slow down"), ProviderErrorKind.RATE_LIMIT),
        (SandboxException("down"), ProviderErrorKind.UNAVAILABLE),
        (httpx.ConnectError("no route"), ProviderErrorKind.UNAVAILABLE),
    ],
)
def test_e2b_being_unavailable_never_raises_or_shows_the_key(error, kind) -> None:
    sandbox, _ = e2b(error)

    result, check = sandbox.run(RUN), sandbox.check_connection({"api_key": "e2b_key"})

    assert result.error_code is SandboxErrorCode.UNAVAILABLE
    assert "e2b_key" not in result.stderr
    assert (check.ok, check.error_kind) == (False, kind)
