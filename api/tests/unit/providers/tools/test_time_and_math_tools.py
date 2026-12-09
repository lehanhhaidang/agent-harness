"""Time and math tools (spec P3-02, items 6 and 11)."""

from datetime import UTC, datetime

import pytest

from enums.tools import ToolErrorCode
from providers.tool.math import MathToolPlugin
from providers.tool.time import TimeToolPlugin
from tests.fakes.tools import invocation

NOW = datetime(2026, 12, 9, 7, 30, tzinfo=UTC)


@pytest.fixture
def time_tools() -> TimeToolPlugin:
    return TimeToolPlugin(clock=lambda: NOW)


def test_current_time_in_a_named_zone(time_tools) -> None:
    outcome = time_tools.invoke(invocation("current_time", {"timezone": "Asia/Ho_Chi_Minh"}))

    assert outcome.text == "2026-12-09T14:30:00+07:00 (Wednesday, Asia/Ho_Chi_Minh)"


def test_current_time_falls_back_to_the_admin_default_then_utc(time_tools) -> None:
    tokyo = time_tools.invoke(invocation("current_time", {}, settings={"default_timezone": "Asia/Tokyo"}))
    utc = time_tools.invoke(invocation("current_time", {}))

    assert tokyo.text.startswith("2026-12-09T16:30:00+09:00")
    assert utc.text.endswith("(Wednesday, UTC)")


def test_convert_timezone(time_tools) -> None:
    outcome = time_tools.invoke(
        invocation(
            "convert_timezone",
            {"datetime": "2026-12-09T09:00", "from_timezone": "Europe/Paris", "to_timezone": "Asia/Shanghai"},
        )
    )

    assert outcome.text.startswith("2026-12-09T16:00:00+08:00")


def test_weekday_and_timestamps(time_tools) -> None:
    weekday = time_tools.invoke(invocation("weekday", {"date": "2026-01-01"}))
    local = time_tools.invoke(invocation("timestamp_to_local", {"timestamp": 0, "timezone": "Asia/Tokyo"}))
    stamp = time_tools.invoke(
        invocation("local_to_timestamp", {"datetime": "1970-01-01T09:00", "timezone": "Asia/Tokyo"})
    )

    assert weekday.text == "2026-01-01 is a Thursday."
    assert local.text.startswith("1970-01-01T09:00:00+09:00")
    assert stamp.text.startswith("0 ")


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("current_time", {"timezone": "Mars/Base"}),
        ("weekday", {"date": "tomorrow"}),
        ("convert_timezone", {"datetime": "noon", "from_timezone": "UTC", "to_timezone": "UTC"}),
        ("current_time", {"zone": "UTC"}),
    ],
)
def test_unknown_zones_bad_dates_and_unknown_arguments_are_invalid(time_tools, tool, arguments) -> None:
    outcome = time_tools.invoke(invocation(tool, arguments))

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS


@pytest.mark.parametrize(
    ("expression", "expected"),
    [("(12.5 * 4) / 3", "16.666666666666668"), ("sqrt(16) + max(1, 2)", "6.0"), ("2 ** 10 % 7", "2"), ("-pi", "-3.14")],
)
def test_calculate_evaluates_arithmetic(expression, expected) -> None:
    outcome = MathToolPlugin().invoke(invocation("calculate", {"expression": expression}))

    assert outcome.error_code is None
    assert outcome.text.startswith(f"{expression} = {expected}")


@pytest.mark.parametrize(
    "expression",
    ['__import__("os")', "x + 1", "1 / 0", '"a" * 3', "2 ** 4001", "9 ** 4000 ** 4000", "open('f')", "1 +"],
)
def test_calculate_refuses_names_text_and_huge_numbers(expression) -> None:
    outcome = MathToolPlugin().invoke(invocation("calculate", {"expression": expression}))

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS


def test_calculate_refuses_long_input() -> None:
    outcome = MathToolPlugin().invoke(invocation("calculate", {"expression": "1+" * 600 + "1"}))

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS
