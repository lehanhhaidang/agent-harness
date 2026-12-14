"""One run of untrusted Python in Monty.

Invariants:
- Every run gets a fresh worker process and interpreter; nothing survives between runs.
- No host function, mount, or OS handler is passed in, so the code has no files, network, or environment.
- The value of the last expression is turned into text and cut inside the interpreter, under its memory limit,
  so a huge value never reaches this process.
"""

import ast
import time
from dataclasses import dataclass

from pydantic_monty import (
    CollectStreams,
    Monty,
    MontyCrashedError,
    MontyError,
    MontyRuntimeError,
    MontySession,
    ResourceLimits,
)

RESULT_NAME = "_harness_result"
TIMEOUT = "sandbox_timeout"
MEMORY = "sandbox_memory"
OUTPUT_LIMIT = "sandbox_output_limit"
ERROR = "sandbox_error"
MEGABYTE = 1024 * 1024
OUTPUT_SLACK_BYTES = 64 * 1024
"""Room for the collector's own overhead per printed piece."""


@dataclass(frozen=True, slots=True)
class Limits:
    timeout_seconds: float
    memory_mb: int
    output_chars: int


@dataclass(frozen=True, slots=True)
class Finished:
    stdout: str
    stderr: str
    result: str
    error_code: str | None
    duration_ms: int


class _Output:
    """Printed text. The collector stops the run past a byte cap; the character limit is applied afterwards."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.cap = limit * 4 + OUTPUT_SLACK_BYTES
        self.collector = CollectStreams(max_bytes=self.cap)

    def text(self, stream: str) -> str:
        return "".join(text for name, text in self.collector.output if name == stream)

    @property
    def over(self) -> bool:
        return sum(len(text) for _, text in self.collector.output) > self.limit


def run(pool: Monty, code: str, limits: Limits) -> Finished:
    """Never raises for anything the code does. Raises `TimeoutError` when no worker is free in time."""
    output = _Output(limits.output_chars)
    started = time.monotonic()
    result, error_code, problem = "", None, ""
    try:
        with pool.checkout(
            limits=ResourceLimits(
                max_feed_duration_secs=limits.timeout_seconds,
                max_total_sleep_secs=limits.timeout_seconds,
                max_memory=limits.memory_mb * MEGABYTE,
            )
        ) as session:
            result = _evaluated(session, code, output)
    except MontyError as error:
        error_code, problem = _failure(error, output)
    if output.over:
        error_code, problem = OUTPUT_LIMIT, ""
    return Finished(
        stdout=output.text("stdout")[: limits.output_chars],
        stderr=(output.text("stderr") + problem)[: limits.output_chars],
        result=result,
        error_code=error_code,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _evaluated(session: MontySession, code: str, output: _Output) -> str:
    named = with_named_result(code)
    session.feed_run(named or code, print_callback=output.collector)
    if named is None:
        return ""
    shown = session.feed_run(
        f"'' if {RESULT_NAME} is None else repr({RESULT_NAME})[:{output.limit}]", print_callback=output.collector
    )
    return shown if isinstance(shown, str) else ""


def with_named_result(code: str) -> str | None:
    """`code` with its last expression assigned to a name, on the same line; None when it does not end in one.

    Only parses; invalid code is left for the interpreter to report.
    """
    try:
        body = ast.parse(code).body
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    if not body or not isinstance(body[-1], ast.Expr):
        return None
    last = body[-1]
    lines = code.encode().splitlines(keepends=True)
    start = sum(len(line) for line in lines[: last.lineno - 1]) + last.col_offset
    end = sum(len(line) for line in lines[: (last.end_lineno or 1) - 1]) + (last.end_col_offset or 0)
    raw = code.encode()
    return f"{raw[:start].decode()}{RESULT_NAME} = ({raw[start:end].decode()}\n){raw[end:].decode()}"


def _failure(error: MontyError, output: _Output) -> tuple[str, str]:
    if isinstance(error, MontyCrashedError):
        return (TIMEOUT, "") if error.timed_out else (ERROR, "The interpreter stopped unexpectedly.")
    message = str(error)
    if message.startswith("TimeoutError: ") and "limit exceeded" in message:
        return TIMEOUT, ""
    if message.startswith("MemoryError: memory limit exceeded"):
        return (OUTPUT_LIMIT if message.endswith(f"> {output.cap} bytes") else MEMORY), ""
    if isinstance(error, MontyRuntimeError):
        return ERROR, error.display().replace(f"{RESULT_NAME} = (", "")
    return ERROR, f"{type(error.exception()).__name__}: {error}"
