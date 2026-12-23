"""Pydantic Monty, in our own `sandbox` service (spec P3-05, item 1).

The service's URL and key come from the operator, not from anyone who could aim them elsewhere, and it lives on
a private network, so it is reached without the guarded outbound client (see `libs/outbound_http.py`).
"""

from pathlib import Path

import httpx
from pydantic import BaseModel, ValidationError

from enums.providers import ProviderErrorKind
from enums.sandbox import SandboxErrorCode
from services.providers.contracts import ConnectionCheck, CredentialValues
from services.sandbox.contracts import RunResult, SandboxLimits, SandboxManifest, SandboxRun

MODULES = (
    "asyncio, base64, binascii, bisect, collections, colorsys, copy, csv, dataclasses, datetime, decimal, fnmatch, "
    "functools, hashlib, itertools, json, math, random, re, statistics, sys, time, tomllib, typing, unicodedata"
)
"""Those useful without files; a test imports each one in the real interpreter."""
MANIFEST = SandboxManifest(
    name="monty",
    label="Built-in Python (Monty)",
    description="A safe Python interpreter that comes with Agent Harness: a subset of Python with part of the standard "
    "library, no extra packages, no files, and no network.",
    model_note=f"The interpreter runs a subset of Python. Only these modules exist: {MODULES}. Any other import fails, "
    "including the rest of the standard library. Not supported: yield (generator expressions work), del, super(), "
    "@property, @classmethod, @staticmethod, custom exception classes, dir(), globals(), and input().",
)
ANSWER_GRACE_SECONDS = 12
"""On top of the run's own time limit: waiting for a free interpreter and the answer's way back."""


class _Answer(BaseModel):
    stdout: str
    stderr: str
    result: str
    error_code: SandboxErrorCode | None
    duration_ms: int


class MontySandbox:
    def __init__(
        self, url: str | None, key: str | None, key_file: Path, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._url = url
        self._key = key
        self._key_file = key_file
        self._transport = transport

    @property
    def manifest(self) -> SandboxManifest:
        return MANIFEST

    def run(self, run: SandboxRun) -> RunResult:
        body = {
            "code": run.code,
            "timeout_seconds": run.limits.timeout_seconds,
            "memory_mb": run.limits.memory_mb,
            "output_chars": run.limits.output_chars,
        }
        if not self._url:
            return _unavailable("The operator has not set up the sandbox service.")
        try:
            headers = {"Authorization": f"Bearer {self._read_key()}"}
            timeout = httpx.Timeout(run.limits.timeout_seconds + ANSWER_GRACE_SECONDS, connect=3.0)
            with httpx.Client(transport=self._transport, timeout=timeout, trust_env=False) as client:
                response = client.post(f"{self._url.rstrip('/')}/run", json=body, headers=headers)
            response.raise_for_status()
            answer = _Answer.model_validate_json(response.content)
        except httpx.HTTPStatusError as error:
            busy = error.response.status_code == httpx.codes.SERVICE_UNAVAILABLE
            return _unavailable("It is busy; try again." if busy else "It refused the request.")
        except (httpx.HTTPError, ValidationError, OSError):
            return _unavailable("It could not be reached.")
        return RunResult(**answer.model_dump())

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        return checked(self.run(SandboxRun("print(1 + 1)", SandboxLimits(), credentials)))

    def _read_key(self) -> str:
        """Read for each run: the service may create the file after this process started."""
        return self._key or self._key_file.read_text(encoding="utf-8").strip()


def checked(result: RunResult) -> ConnectionCheck:
    """The outcome of running `print(1 + 1)`."""
    if result.error_code is None and result.stdout.strip() == "2":
        return ConnectionCheck(ok=True)
    return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.UNAVAILABLE, message=result.stderr or None)


def _unavailable(message: str) -> RunResult:
    return RunResult(stderr=f"The code sandbox is unavailable. {message}", error_code=SandboxErrorCode.UNAVAILABLE)
