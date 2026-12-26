"""Read a list of questions from a spreadsheet or a CSV file (spec P7-02, item 1)."""

import csv
import io
from collections.abc import Iterable, Iterator, Sequence
from itertools import chain
from typing import Any, Protocol

from enums.evaluation import QuestionFileProblem
from services.chat.service import MAX_QUESTION_LENGTH
from services.evaluation.run_contracts import (
    MAX_CRITERION_LENGTH,
    InvalidEvaluationError,
    InvalidQuestionFileError,
    Question,
)
from services.files.checks import check_unpacked_size, content_matches, extension_of
from services.files.contracts import FileUnpacksTooLargeError
from services.workflows.run_contracts import NodeFailedError

QUESTION, EXPECTED_ANSWER, CRITERIA = "question", "expected_answer", "criteria"
HEADERS = (QUESTION, EXPECTED_ANSWER, CRITERIA)
EXAMPLES = (
    ("What are your opening hours?", "Monday to Friday, 9:00 to 17:00.", ""),
    ("Who can approve a refund?", "", "Says whom to contact, without promising a refund."),
)
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ANSWER_LENGTH = 20_000
LENGTH_LIMITS = (
    f"A question may have {MAX_QUESTION_LENGTH} characters, an expected answer {MAX_ANSWER_LENGTH}, "
    f"and a criterion {MAX_CRITERION_LENGTH}."
)


class Workbooks(Protocol):
    """Spreadsheet values only; formulas are never evaluated."""

    def read(self, raw: bytes) -> Iterator[tuple[str, list[Any]]]: ...

    def write(self, rows: list[list[Any]]) -> bytes: ...


def template(workbooks: Workbooks) -> bytes:
    return workbooks.write([list(HEADERS), *(list(row) for row in EXAMPLES)])


def checked_question(written: Question) -> Question:
    """A question typed by hand, held to the limits of an uploaded one. Raises `InvalidEvaluationError`."""
    clean = _question(written.question, written.expected_answer, written.criterion)
    if not clean.question:
        raise InvalidEvaluationError("Write a question.")
    if _too_long(clean):
        raise InvalidEvaluationError(f"The text is too long. {LENGTH_LIMITS}")
    return clean


def read_questions(
    filename: str, data: bytes, workbooks: Workbooks, max_rows: int
) -> tuple[list[Question], tuple[str, ...]]:
    """The questions of the first sheet, and the names of the columns that were ignored.

    Raises `InvalidQuestionFileError` with what to change.
    """
    rows = _rows(filename, data, workbooks)
    header = [_text(cell) for cell in next(rows, [])]
    columns = {name.lower().replace(" ", "_"): index for index, name in reversed(list(enumerate(header))) if name}
    if QUESTION not in columns:
        found = ", ".join(name for name in header if name) or "none"
        raise InvalidQuestionFileError(
            QuestionFileProblem.NO_QUESTION_COLUMN,
            f"The first row must name a column `{QUESTION}`. Columns found: {found}.",
        )
    questions: list[Question] = []
    for number, row in enumerate(rows, start=2):
        question = _question(*(_cell(row, columns.get(name)) for name in HEADERS))
        if not question.question:
            if any(_text(cell) for cell in row):
                raise InvalidQuestionFileError(
                    QuestionFileProblem.ROW_WITHOUT_QUESTION, f"Row {number} has no question.", number
                )
            continue
        if _too_long(question):
            raise InvalidQuestionFileError(
                QuestionFileProblem.ROW_TOO_LONG,
                f"Row {number} is too long. {LENGTH_LIMITS}",
                number,
            )
        if len(questions) == max_rows:
            raise InvalidQuestionFileError(
                QuestionFileProblem.TOO_MANY_QUESTIONS,
                f"The file has more than {max_rows} questions. Split it into smaller sets.",
            )
        questions.append(question)
    if not questions:
        raise InvalidQuestionFileError(QuestionFileProblem.NO_QUESTIONS, "The file has no questions.")
    ignored = tuple(name for name in header if name and name.lower().replace(" ", "_") not in HEADERS)
    return questions, ignored


def _rows(filename: str, data: bytes, workbooks: Workbooks) -> Iterator[Sequence[Any]]:
    extension = extension_of(filename)
    if extension not in {"xlsx", "csv"}:
        raise InvalidQuestionFileError(QuestionFileProblem.UNSUPPORTED_TYPE, "Upload an .xlsx or .csv file.")
    if len(data) > MAX_FILE_BYTES:
        raise InvalidQuestionFileError(
            QuestionFileProblem.TOO_LARGE, f"The file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB."
        )
    if not content_matches(extension, data):
        raise _unreadable()
    try:
        check_unpacked_size(extension, data)
    except FileUnpacksTooLargeError as error:
        raise InvalidQuestionFileError(QuestionFileProblem.TOO_LARGE, error.message) from error
    return _csv_rows(data) if extension == "csv" else _first_sheet(workbooks.read(data))


def _first_sheet(cells: Iterable[tuple[str, list[Any]]]) -> Iterator[Sequence[Any]]:
    first: str | None = None
    try:
        for sheet, row in cells:
            if first is None:
                first = sheet
            if sheet != first:
                return
            yield row
    except NodeFailedError as error:
        raise _unreadable() from error


def _csv_rows(data: bytes) -> Iterator[Sequence[Any]]:
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError as error:
        raise InvalidQuestionFileError(
            QuestionFileProblem.NOT_UTF8, "Save the CSV file with UTF-8 encoding."
        ) from error
    lines = io.StringIO(text, newline="")
    header = lines.readline()
    delimiter = max(",;\t", key=header.count)
    try:
        yield from csv.reader(chain([header], lines), delimiter=delimiter)
    except csv.Error as error:
        raise _unreadable() from error


def _unreadable() -> InvalidQuestionFileError:
    return InvalidQuestionFileError(QuestionFileProblem.UNREADABLE, "The file is damaged or is not what its name says.")


def _question(question: Any, expected_answer: Any, criterion: Any) -> Question:
    return Question(_text(question), _text(expected_answer) or None, _text(criterion) or None)


def _too_long(question: Question) -> bool:
    return (
        len(question.question) > MAX_QUESTION_LENGTH
        or len(question.expected_answer or "") > MAX_ANSWER_LENGTH
        or len(question.criterion or "") > MAX_CRITERION_LENGTH
    )


def _cell(row: Sequence[Any], index: int | None) -> str:
    return _text(row[index]) if index is not None and index < len(row) else ""


def _text(value: Any) -> str:
    # A NUL character cannot be stored.
    return "" if value is None else str(value).replace("\x00", "").strip()
