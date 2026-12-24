"""Records, ports, and errors of question sets and evaluations (spec P7-02)."""

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import NewType, Protocol
from uuid import UUID

from enums.evaluation import (
    AnswerStatus,
    EvaluationStatus,
    MetricName,
    QuestionFileProblem,
    QuestionKind,
    QuestionSetStatus,
)
from libs.caller import AppId, WorkspaceId
from services.chat.contracts import Owner
from services.evaluation.contracts import JudgeUsage, MetricProblem, ModelChoice, Verdict

QuestionSetId = NewType("QuestionSetId", UUID)
QuestionId = NewType("QuestionId", UUID)
EvaluationId = NewType("EvaluationId", UUID)
AnswerId = NewType("AnswerId", UUID)

MAX_VARIANTS = 2
MAX_NAME_LENGTH = 200
MAX_PROMPT_LENGTH = 100_000
MAX_CRITERIA = 5
MAX_CRITERION_LENGTH = 500


def conversation_scope(evaluation_id: EvaluationId) -> str:
    """Marks the conversations an evaluation makes, so they can be deleted with it."""
    return f"evaluation:{evaluation_id}"


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class Question:
    question: str
    expected_answer: str | None = None
    criterion: str | None = None
    """What the answer to this question has to meet, in one sentence."""


@dataclass(frozen=True, slots=True)
class QuestionSource:
    """What a generated question was written from. Still readable after the document is deleted."""

    kind: QuestionKind
    document_name: str
    passage: str


@dataclass(frozen=True, slots=True)
class StoredQuestion:
    id: QuestionId
    question: str
    expected_answer: str | None
    source: QuestionSource | None = None
    criterion: str | None = None


@dataclass(frozen=True, slots=True)
class GenerationProgress:
    wanted: int
    made: int
    skipped: int
    """Tries that gave no usable question."""
    usage: JudgeUsage
    error_code: str | None


@dataclass(frozen=True, slots=True)
class QuestionSet:
    id: QuestionSetId
    name: str
    questions: int
    with_expected_answer: int
    created_at: datetime
    status: QuestionSetStatus = QuestionSetStatus.READY
    generation: GenerationProgress | None = None
    """None for a set that was uploaded or written by hand."""
    with_criterion: int = 0


@dataclass(frozen=True, slots=True)
class VariantInput:
    """What to try instead of what the agent runs with now; None keeps that part."""

    prompt: str | None = None
    model: ModelChoice | None = None


@dataclass(frozen=True, slots=True)
class Variant:
    """What an evaluation asks the agent with, copied when it started."""

    prompt: str
    model: ModelChoice


@dataclass(frozen=True, slots=True)
class EvaluationInput:
    question_set_id: QuestionSetId
    app_id: AppId
    variants: tuple[VariantInput, ...]
    metrics: tuple[str, ...]
    judge: ModelChoice | None = None
    embedding: ModelChoice | None = None
    use_tools: bool = True
    criteria: tuple[str, ...] = ()
    """Checked on every answer, besides the criterion a question has of its own."""


@dataclass(frozen=True, slots=True)
class NewEvaluation:
    question_set: QuestionSet
    app_id: AppId
    app_name: str
    variants: tuple[Variant, ...]
    metrics: tuple[MetricName, ...]
    judge: ModelChoice | None
    embedding: ModelChoice | None
    use_tools: bool
    criteria: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Counts:
    waiting: int = 0
    """Not answered yet, the ones being answered included."""
    done: int = 0
    failed: int = 0

    @property
    def total(self) -> int:
        return self.waiting + self.done + self.failed


@dataclass(frozen=True, slots=True)
class Evaluation:
    id: EvaluationId
    question_set_name: str
    app_id: AppId | None
    """None once the agent is deleted."""
    app_name: str
    variants: tuple[Variant, ...]
    metrics: tuple[MetricName, ...]
    criteria: tuple[str, ...]
    judge: ModelChoice | None
    """Set whenever a metric or a criterion, also one of a single question, needs it."""
    embedding: ModelChoice | None
    use_tools: bool
    status: EvaluationStatus
    error_code: str | None
    counts: Counts
    judge_usage: JudgeUsage
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class ClaimedAnswer:
    """A question for one variant that this worker now answers."""

    id: AnswerId
    variant: int
    question: str
    expected_answer: str | None
    criterion: str | None = None


@dataclass(frozen=True, slots=True)
class AnswerResult:
    """What an answer became. `error_code` set means it failed and has no scores."""

    answer: str = ""
    contexts: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    """Names of the tools the agent called, in order."""
    scores: Mapping[MetricName, float] | None = None
    problems: tuple[MetricProblem, ...] = ()
    verdicts: tuple[Verdict, ...] = ()
    error_code: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


@dataclass(frozen=True, slots=True)
class StoredAnswer:
    id: AnswerId
    position: int
    """The question's place in its set, from 1."""
    variant: int
    question: str
    expected_answer: str | None
    status: AnswerStatus
    result: AnswerResult
    criterion: str | None = None


@dataclass(frozen=True, slots=True)
class Page:
    """Which questions, with all their variants."""

    offset: int
    limit: int
    failed_criteria: bool = False
    """Only questions where an answer failed a criterion; `offset` and `limit` count those."""


# ---------- errors ----------


class EvaluationsError(Exception):
    """`message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class QuestionSetNotFoundError(EvaluationsError):
    message = "This question set does not exist."


class QuestionSetNameTakenError(EvaluationsError):
    message = "A question set with this name already exists."


class QuestionNotFoundError(EvaluationsError):
    message = "This question is not in the question set any more."


class QuestionSetFullError(EvaluationsError):
    def __init__(self, max_questions: int) -> None:
        super().__init__(f"A question set can have at most {max_questions} questions.")


class QuestionSetEmptyError(EvaluationsError):
    message = "This question set has no questions yet."


class QuestionSetNotReadyError(EvaluationsError):
    message = "The questions of this set are not ready. Review the generated questions first."


class QuestionSetGeneratingError(EvaluationsError):
    message = "The questions of this set are still being generated. Stop it first."


class KnowledgeEmptyError(EvaluationsError):
    message = "The chosen documents have no passage that is long enough to ask about."


class InvalidQuestionFileError(EvaluationsError):
    """`reason` lets the Admin UI say what to change in its own language; `row` is the row of the file."""

    def __init__(self, reason: QuestionFileProblem, message: str, row: int | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.row = row


class EvaluationNotFoundError(EvaluationsError):
    message = "This evaluation does not exist."


class EvaluationAgentNotFoundError(EvaluationsError):
    message = "The chosen agent does not exist."


class EvaluationAgentNotReadyError(EvaluationsError):
    message = "The agent needs a published prompt and a model before it can be evaluated."


class InvalidEvaluationError(EvaluationsError):
    message = "Some settings of the evaluation are invalid."


class MissingExpectedAnswersError(EvaluationsError):
    message = "The chosen metrics compare with an expected answer, and this question set has none."


class TooManyEvaluationsError(EvaluationsError):
    message = "Too many evaluations are running. Wait for one to end or stop one."


class EvaluationActiveError(EvaluationsError):
    message = "The evaluation is still running. Stop it first."


# ---------- ports ----------


class QuestionSetStore(Protocol):
    """Every call is scoped by `workspace_id`; another workspace's ids behave as missing."""

    def all(self, workspace_id: WorkspaceId) -> list[QuestionSet]:
        """Newest first."""
        ...

    def get(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> QuestionSet:
        """Raises `QuestionSetNotFoundError`."""
        ...

    def questions(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> list[StoredQuestion]: ...

    def create(self, workspace_id: WorkspaceId, name: str, questions: Sequence[Question]) -> QuestionSet:
        """Raises `QuestionSetNameTakenError`."""
        ...

    def rename(self, workspace_id: WorkspaceId, set_id: QuestionSetId, name: str) -> QuestionSet:
        """Raises `QuestionSetNotFoundError` or `QuestionSetNameTakenError`."""
        ...

    def add_question(
        self, workspace_id: WorkspaceId, set_id: QuestionSetId, question: Question, *, max_questions: int
    ) -> StoredQuestion:
        """At the end of the set.

        Raises `QuestionSetNotFoundError`, `QuestionSetGeneratingError`, or `QuestionSetFullError`."""
        ...

    def replace_question(
        self, workspace_id: WorkspaceId, set_id: QuestionSetId, question_id: QuestionId, question: Question
    ) -> StoredQuestion:
        """Raises `QuestionNotFoundError`."""
        ...

    def remove_question(self, workspace_id: WorkspaceId, set_id: QuestionSetId, question_id: QuestionId) -> None:
        """The others keep their order. Raises `QuestionNotFoundError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        """Evaluations that used it keep their own copy.

        Raises `QuestionSetNotFoundError` or `QuestionSetGeneratingError`."""
        ...


class EvaluationStore(Protocol):
    """Every call is scoped by `workspace_id`; another workspace's ids behave as missing."""

    def channel(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[Owner, str]:
        """The agent's hidden `evaluation` channel, created on first use, and the agent's name.

        Raises `EvaluationAgentNotFoundError`.
        """
        ...

    def create(self, workspace_id: WorkspaceId, new: NewEvaluation, *, max_active: int) -> EvaluationId:
        """Copies the questions, once per variant. Raises `TooManyEvaluationsError`."""
        ...

    def newest(self, workspace_id: WorkspaceId, limit: int) -> list[Evaluation]:
        """Newest first."""
        ...

    def get(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> Evaluation:
        """Raises `EvaluationNotFoundError`."""
        ...

    def answers(
        self, workspace_id: WorkspaceId, evaluation_id: EvaluationId, page: Page | None = None
    ) -> list[StoredAnswer]:
        """By question, then variant."""
        ...

    def scores(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> list[StoredAnswer]:
        """Every answer without its long texts; its own criterion is there."""
        ...

    def resume(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId, *, max_active: int) -> bool:
        """Set failed answers and the evaluation back to pending; False when nothing is left to answer.

        Raises `EvaluationNotFoundError`, `EvaluationActiveError`, or `TooManyEvaluationsError`.
        """
        ...

    def delete(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        """With its answers and conversations. Raises `EvaluationNotFoundError` or `EvaluationActiveError`."""
        ...

    def claim(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId, limit: int) -> list[ClaimedAnswer]:
        """Take the next answers of an active evaluation and mark it running. Answers a dead worker left are taken
        again, at most twice. The caller holds the evaluation's `EvaluationLock`."""
        ...

    def save(
        self,
        workspace_id: WorkspaceId,
        evaluation_id: EvaluationId,
        results: Mapping[AnswerId, AnswerResult],
        usage: JudgeUsage,
    ) -> bool:
        """False, with nothing stored, for an evaluation that was deleted."""
        ...

    def finish(
        self,
        workspace_id: WorkspaceId,
        evaluation_id: EvaluationId,
        status: EvaluationStatus,
        error_code: str | None = None,
    ) -> None:
        """Only an active evaluation can end; others keep their status."""
        ...

    def forget_conversations(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        """Delete the conversations its answers were made in."""
        ...


class EvaluationLock(Protocol):
    def hold(self, evaluation_id: EvaluationId) -> AbstractContextManager[bool]:
        """Whether this worker now holds the evaluation. Expires on its own after the worker died."""
        ...


class EvaluationQueue(Protocol):
    def enqueue(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None: ...
