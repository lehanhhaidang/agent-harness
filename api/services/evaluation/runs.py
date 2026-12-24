"""Question sets and evaluations as admins use them (spec P7-02)."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from enums.evaluation import EvaluationStatus, QuestionSetStatus
from libs.caller import AdminCaller
from services.chat.contracts import ChatConfigSource, ChatNotConfiguredError, ModelCredentials
from services.evaluation.contracts import METRICS, ModelChoice, ScoringRequest, Verdict
from services.evaluation.question_files import Workbooks, checked_question, read_questions, template
from services.evaluation.run_contracts import (
    MAX_CRITERIA,
    MAX_CRITERION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_PROMPT_LENGTH,
    MAX_VARIANTS,
    Evaluation,
    EvaluationAgentNotReadyError,
    EvaluationId,
    EvaluationInput,
    EvaluationQueue,
    EvaluationStore,
    InvalidEvaluationError,
    MissingExpectedAnswersError,
    NewEvaluation,
    Page,
    Question,
    QuestionId,
    QuestionSet,
    QuestionSetEmptyError,
    QuestionSetId,
    QuestionSetNotReadyError,
    QuestionSetStore,
    StoredAnswer,
    StoredQuestion,
    Variant,
    VariantInput,
)
from services.evaluation.service import EvaluationService
from services.evaluation.summary import EvaluationSummary, summarize

MAX_LISTED = 100
_UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
"""Control characters a spreadsheet cannot hold."""
MAX_CELL_LENGTH = 32_767


@dataclass(frozen=True, slots=True)
class QuestionSetService:
    store: QuestionSetStore
    workbooks: Workbooks
    max_rows: Callable[[], int]

    def template(self) -> bytes:
        return template(self.workbooks)

    def all(self, caller: AdminCaller) -> list[QuestionSet]:
        return self.store.all(caller.workspace_id)

    def get(self, caller: AdminCaller, set_id: QuestionSetId) -> tuple[QuestionSet, list[StoredQuestion]]:
        found = self.store.get(caller.workspace_id, set_id)
        return found, self.store.questions(caller.workspace_id, set_id)

    def upload(self, caller: AdminCaller, name: str, filename: str, data: bytes) -> tuple[QuestionSet, tuple[str, ...]]:
        """The new set and the columns of the file that were ignored.

        Raises `InvalidQuestionFileError`, `InvalidEvaluationError`, or `QuestionSetNameTakenError`.
        """
        clean = set_name(name)
        questions, ignored = read_questions(filename, data, self.workbooks, self.max_rows())
        return self.store.create(caller.workspace_id, clean, questions), ignored

    def create_empty(self, caller: AdminCaller, name: str) -> QuestionSet:
        """Raises `InvalidEvaluationError` or `QuestionSetNameTakenError`."""
        return self.store.create(caller.workspace_id, set_name(name), [])

    def rename(self, caller: AdminCaller, set_id: QuestionSetId, name: str) -> QuestionSet:
        """Evaluations that used it keep the old name."""
        return self.store.rename(caller.workspace_id, set_id, set_name(name))

    def delete(self, caller: AdminCaller, set_id: QuestionSetId) -> None:
        self.store.delete(caller.workspace_id, set_id)

    def add_question(self, caller: AdminCaller, set_id: QuestionSetId, question: Question) -> StoredQuestion:
        """Raises `InvalidEvaluationError`, `QuestionSetNotFoundError`, or `QuestionSetFullError`."""
        checked = checked_question(question)
        return self.store.add_question(caller.workspace_id, set_id, checked, max_questions=self.max_rows())

    def replace_question(
        self, caller: AdminCaller, set_id: QuestionSetId, question_id: QuestionId, question: Question
    ) -> StoredQuestion:
        """Raises `InvalidEvaluationError` or `QuestionNotFoundError`."""
        checked = checked_question(question)
        return self.store.replace_question(caller.workspace_id, set_id, question_id, checked)

    def remove_question(self, caller: AdminCaller, set_id: QuestionSetId, question_id: QuestionId) -> None:
        self.store.remove_question(caller.workspace_id, set_id, question_id)


@dataclass(frozen=True, slots=True)
class EvaluationRunService:
    store: EvaluationStore
    question_sets: QuestionSetStore
    scoring: EvaluationService
    agents: ChatConfigSource
    credentials: ModelCredentials
    queue: EvaluationQueue
    workbooks: Workbooks
    max_active: Callable[[], int]

    def start(self, caller: AdminCaller, wanted: EvaluationInput) -> Evaluation:
        """Everything that can be wrong is checked first, so a refused evaluation costs nothing.

        Raises `EvaluationsError` or `InvalidEvaluationRequestError`.
        """
        workspace_id = caller.workspace_id
        if not 1 <= len(wanted.variants) <= MAX_VARIANTS:
            raise InvalidEvaluationError(f"Choose between 1 and {MAX_VARIANTS} variants.")
        criteria = _criteria(wanted.criteria)
        questions = self.question_sets.get(workspace_id, wanted.question_set_id)
        scoring = ScoringRequest(
            wanted.metrics, wanted.judge, wanted.embedding, criteria, own_criteria=questions.with_criterion > 0
        )
        metrics, judge, _ = self.scoring.check(workspace_id, scoring)
        if questions.status is not QuestionSetStatus.READY:
            raise QuestionSetNotReadyError
        if not questions.questions:
            raise QuestionSetEmptyError
        if any(METRICS[m].needs_expected_answer for m in metrics) and not questions.with_expected_answer:
            raise MissingExpectedAnswersError
        owner, app_name = self.store.channel(workspace_id, wanted.app_id)
        try:
            config = self.agents.resolve(owner)
        except ChatNotConfiguredError as error:
            raise EvaluationAgentNotReadyError from error
        running = Variant(config.prompt_template, ModelChoice(config.provider, config.model))
        variants = tuple(_variant(v, running) for v in wanted.variants)
        if len(set(variants)) != len(variants):
            raise InvalidEvaluationError("The two variants are the same. Change the prompt or the model of one.")
        for provider in {variant.model.provider for variant in variants}:
            try:
                self.credentials.get(workspace_id, provider)
            except ChatNotConfiguredError as error:
                raise InvalidEvaluationError(f"Configure the {provider} provider first.") from error
        new = NewEvaluation(
            question_set=questions,
            app_id=wanted.app_id,
            app_name=app_name,
            variants=variants,
            metrics=tuple(metrics),
            judge=wanted.judge if judge else None,
            embedding=wanted.embedding if any(METRICS[m].needs_embedding for m in metrics) else None,
            use_tools=wanted.use_tools,
            criteria=criteria,
        )
        evaluation_id = self.store.create(workspace_id, new, max_active=self.max_active())
        self.queue.enqueue(workspace_id, evaluation_id)
        return self.store.get(workspace_id, evaluation_id)

    def all(self, caller: AdminCaller) -> list[Evaluation]:
        """The newest ones."""
        return self.store.newest(caller.workspace_id, MAX_LISTED)

    def get(self, caller: AdminCaller, evaluation_id: EvaluationId) -> tuple[Evaluation, EvaluationSummary]:
        evaluation = self.store.get(caller.workspace_id, evaluation_id)
        answers = self.store.scores(caller.workspace_id, evaluation_id)
        return evaluation, summarize(answers, evaluation.metrics, len(evaluation.criteria), len(evaluation.variants))

    def answers(self, caller: AdminCaller, evaluation_id: EvaluationId, page: Page) -> list[StoredAnswer]:
        self.store.get(caller.workspace_id, evaluation_id)
        return self.store.answers(caller.workspace_id, evaluation_id, page)

    def cancel(self, caller: AdminCaller, evaluation_id: EvaluationId) -> Evaluation:
        """Answers being made are finished; no new ones start. Does nothing once the evaluation ended."""
        self.store.get(caller.workspace_id, evaluation_id)
        self.store.finish(caller.workspace_id, evaluation_id, EvaluationStatus.CANCELLED)
        return self.store.get(caller.workspace_id, evaluation_id)

    def resume(self, caller: AdminCaller, evaluation_id: EvaluationId) -> Evaluation:
        """Answer what is missing or failed; finished answers are kept."""
        if self.store.resume(caller.workspace_id, evaluation_id, max_active=self.max_active()):
            self.queue.enqueue(caller.workspace_id, evaluation_id)
        return self.store.get(caller.workspace_id, evaluation_id)

    def delete(self, caller: AdminCaller, evaluation_id: EvaluationId) -> None:
        self.store.delete(caller.workspace_id, evaluation_id)

    def export(self, caller: AdminCaller, evaluation_id: EvaluationId) -> bytes:
        """A spreadsheet with one row per question and variant."""
        evaluation = self.store.get(caller.workspace_id, evaluation_id)
        metrics, shared = evaluation.metrics, range(len(evaluation.criteria))
        answers = self.store.answers(caller.workspace_id, evaluation_id)
        own = any(answer.criterion for answer in answers)
        rows: list[list[Any]] = [
            [
                *("row", "variant", "model", "question", "expected_answer", "answer"),
                *metrics,
                *(name for text in evaluation.criteria for name in (text, f"{text} (reason)")),
                *(("criterion", "criterion_result", "criterion_reason") if own else ()),
                *("tools", "error"),
            ]
        ]
        for answer in answers:
            result, scores = answer.result, answer.result.scores or {}
            rows.append(
                [
                    answer.position,
                    "AB"[answer.variant],
                    evaluation.variants[answer.variant].model.model,
                    answer.question,
                    answer.expected_answer or "",
                    result.answer,
                    *(scores.get(metric) for metric in metrics),
                    *(cell for index in shared for cell in _verdict_cells(result.verdicts, index)),
                    *((answer.criterion or "", *_verdict_cells(result.verdicts, None)) if own else ()),
                    ", ".join(result.tools),
                    result.error_code or "",
                ]
            )
        return self.workbooks.write([[_writable(cell) for cell in row] for row in rows])


def set_name(name: str) -> str:
    clean = name.strip()
    if not clean or len(clean) > MAX_NAME_LENGTH:
        raise InvalidEvaluationError(f"Give the question set a name of at most {MAX_NAME_LENGTH} characters.")
    return clean


def _criteria(wanted: Sequence[str]) -> tuple[str, ...]:
    clean = tuple(" ".join(text.replace("\x00", "").split()) for text in wanted)
    if len(clean) > MAX_CRITERIA:
        raise InvalidEvaluationError(f"Write at most {MAX_CRITERIA} criteria.")
    if any(not 1 <= len(text) <= MAX_CRITERION_LENGTH for text in clean):
        raise InvalidEvaluationError(f"A criterion must have between 1 and {MAX_CRITERION_LENGTH} characters.")
    if len({text.casefold() for text in clean}) != len(clean):
        raise InvalidEvaluationError("The same criterion is written twice.")
    return clean


def _verdict_cells(verdicts: Sequence[Verdict], criterion: int | None) -> tuple[str, str]:
    """Pass or fail, empty when it was not judged, and the reason."""
    found = next((v for v in verdicts if v.criterion == criterion), None)
    if found is None or found.passed is None:
        return "", ""
    return "pass" if found.passed else "fail", found.reason


def _variant(wanted: VariantInput, running: Variant) -> Variant:
    prompt = running.prompt if wanted.prompt is None else wanted.prompt
    if not prompt.strip() or len(prompt) > MAX_PROMPT_LENGTH:
        raise InvalidEvaluationError(f"A prompt must have between 1 and {MAX_PROMPT_LENGTH} characters.")
    model = wanted.model or running.model
    if not model.provider.strip() or not model.model.strip():
        raise InvalidEvaluationError("Choose a provider and a model for each variant.")
    return Variant(prompt, ModelChoice(model.provider.strip(), model.model.strip()))


def _writable(cell: Any) -> Any:
    return _UNWRITABLE.sub("", cell)[:MAX_CELL_LENGTH] if isinstance(cell, str) else cell
