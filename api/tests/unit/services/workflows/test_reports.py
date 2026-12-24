"""What a background run says to its conversation (spec W10-03b, item 3)."""

from typing import Any
from uuid import uuid4

import pytest

from services.workflows.reports import DEFAULT_FAILED_TEXT, DONE_TEXT, MAX_REPORT_CHARS, Report

OUTPUTS: dict[str, Any] = {"id": "A-7", "total": 12.5, "tags": ["é", "b"], "text": "{{id}}"}


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("Order {{id}}: {{ total }} {{missing}}", "Order A-7: 12.5"),
        ("{{tags}}", '["é", "b"]'),
        ("{{text}}", "{{id}}"),
        ("  ", 'id: A-7\ntotal: 12.5\ntags: ["é", "b"]\ntext: {{id}}'),
    ],
)
def test_the_text_of_a_finished_run(text: str, written: str) -> None:
    assert Report(uuid4(), text).written(succeeded=True, outputs=OUTPUTS) == written


def test_a_run_without_outputs_still_says_it_ended() -> None:
    assert Report(uuid4()).written(succeeded=True, outputs={}) == DONE_TEXT


def test_a_run_that_did_not_succeed_shows_no_outputs() -> None:
    assert Report(uuid4(), "{{id}}", "Sorry.").written(succeeded=False, outputs=OUTPUTS) == "Sorry."
    assert Report(uuid4(), "{{id}}").written(succeeded=False, outputs=OUTPUTS) == DEFAULT_FAILED_TEXT


def test_a_long_text_is_cut_and_a_report_survives_storage() -> None:
    report = Report(uuid4(), "{{a}}", "No.")
    assert len(report.written(succeeded=True, outputs={"a": "x" * 30_000})) == MAX_REPORT_CHARS
    assert Report.from_dict(report.to_dict()) == report
