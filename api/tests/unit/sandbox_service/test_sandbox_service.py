"""The sandbox process with the real Monty interpreter (spec P3-05, items 3-6)."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_monty import Monty

from providers.sandbox.monty import MANIFEST, MODULES
from sandbox_service.app import create_app
from sandbox_service.key import service_key
from sandbox_service.runner import Finished, Limits, run, with_named_result

KEY = "sandbox-key-for-tests"


@pytest.fixture(scope="module")
def pool() -> Generator[Monty]:
    with Monty(max_processes=2, checkout_timeout=5, max_checkouts_per_worker=1) as running:
        yield running


def ran(pool: Monty, code: str, *, seconds: float = 2, memory_mb: int = 64, output_chars: int = 2_000) -> Finished:
    return run(pool, code, Limits(seconds, memory_mb, output_chars))


def test_returns_printed_text_and_the_last_expression(pool) -> None:
    finished = ran(pool, "import sys\nprint('hi')\nprint('careful', file=sys.stderr)\nsum(x*x for x in range(10))")

    assert (finished.stdout, finished.stderr, finished.result) == ("hi\n", "careful\n", "285")
    assert finished.error_code is None


@pytest.mark.parametrize(
    ("code", "result"),
    [
        ("x = 3", ""),
        ("None", ""),
        ("[1,\n 2]", "[1, 2]"),
        ("a = 1; a", "1"),
        ('"é" + "ü"  # note', "'éü'"),
        ("*[1], 2", "(1, 2)"),
        ("import json, math\njson.dumps({'pi': round(math.pi, 2)})", "'{\"pi\": 3.14}'"),
    ],
)
def test_the_value_of_the_last_expression(pool, code, result) -> None:
    assert ran(pool, code).result == result


@pytest.mark.parametrize(
    ("code", "error"),
    [
        ("while True: pass", "sandbox_timeout"),
        ("import time\ntime.sleep(60)", "sandbox_timeout"),
        ("x = [0] * 10**9", "sandbox_memory"),
        ("a = []\nwhile True: a.append('x' * 10_000)", "sandbox_memory"),
        ("while True: print('spam')", "sandbox_output_limit"),
        ("print('x' * 3_000)", "sandbox_output_limit"),
        ("1 / 0", "sandbox_error"),
        ("def f(:", "sandbox_error"),
        ("(" * 5_000, "sandbox_error"),
    ],
)
def test_code_past_a_limit_or_broken_is_stopped(pool, code, error) -> None:
    finished = ran(pool, code, seconds=1)

    assert finished.error_code == error
    assert len(finished.stdout) <= 2_000
    assert finished.duration_ms < 4_000


@pytest.mark.parametrize(
    "code",
    [
        "import socket",
        "import subprocess",
        "import pandas",
        "import os\nos.environ['PATH']",
        "import os\nos.listdir('/')",
        "open('/etc/passwd').read()",
        "open('out.txt', 'w').write('x')",
        "import urllib.request\nurllib.request.urlopen('http://127.0.0.1')",
    ],
)
def test_there_is_no_network_file_or_environment(pool, code) -> None:
    finished = ran(pool, code)

    assert finished.error_code == "sandbox_error"
    assert "Error" in finished.stderr
    assert finished.result == ""


def test_every_run_starts_clean(pool) -> None:
    ran(pool, "secret = 42")

    assert "NameError" in ran(pool, "secret").stderr


def test_a_huge_value_is_cut_inside_the_interpreter(pool) -> None:
    finished = ran(pool, "'x' * 10_000_000", output_chars=100)

    assert len(finished.result) == 100


def test_errors_show_the_models_own_code(pool) -> None:
    assert with_named_result("1 / 0") is not None
    stderr = ran(pool, "1 / 0").stderr

    assert "ZeroDivisionError" in stderr
    assert "_dawkeep_result" not in stderr


def body(code: str = "1 + 1") -> dict:
    return {"code": code, "timeout_seconds": 2, "memory_mb": 64, "output_chars": 1_000}


def test_the_service_needs_its_key(monkeypatch) -> None:
    monkeypatch.setenv("SANDBOX_API_KEY", KEY)
    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.post("/run", json=body()).status_code == 401
        assert client.post("/run", json=body(), headers={"Authorization": "Bearer wrong"}).status_code == 401
        answer = client.post("/run", json=body(), headers={"Authorization": f"Bearer {KEY}"})
        assert answer.json()["result"] == "2"
        too_long = {**body(), "timeout_seconds": 10_000}
        assert client.post("/run", json=too_long, headers={"Authorization": f"Bearer {KEY}"}).status_code == 422


def test_a_missing_key_is_generated_once_into_the_shared_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SANDBOX_API_KEY", raising=False)
    monkeypatch.setenv("SANDBOX_KEY_FILE", str(tmp_path / "shared" / "key"))

    first = service_key()

    assert len(first) >= 32
    assert service_key() == first
    assert (tmp_path / "shared" / "key").read_text(encoding="utf-8") == first


def test_the_modules_the_model_is_told_about_exist(pool) -> None:
    """Spec W-run-code-modules, example 3: a library upgrade that drops one fails here."""
    assert MODULES in MANIFEST.model_note
    assert ran(pool, f"import {MODULES}\nprint('ok')").stdout == "ok\n"
    assert "No module named 'secrets'" in ran(pool, "import secrets").stderr


@pytest.mark.parametrize(
    "code",
    [
        "def g():\n    yield 1",
        "a = 1\ndel a",
        "class A:\n    def f(self): return 1\nclass B(A):\n    def f(self): return super().f()\nB().f()",
        "class A:\n    @property\n    def x(self): return 1\nA().x",
        "class A:\n    @classmethod\n    def x(cls): return 1\nA.x()",
        "class A:\n    @staticmethod\n    def x(): return 1\nA.x()",
        "class E(Exception): pass",
        "dir()",
        "globals()",
        "input()",
    ],
)
def test_what_the_model_is_told_to_avoid_still_fails(pool, code) -> None:
    """When one starts to work after an upgrade, drop it from Monty's `model_note`."""
    assert ran(pool, code).error_code == "sandbox_error"
