"""Records and ports of generating questions from documents (spec P7-05a)."""

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from domain.knowledge.properties import PropertyCondition
from enums.evaluation import QuestionKind
from libs.caller import AppId, WorkspaceId
from services.evaluation.contracts import JudgeModel, JudgeUsage, ModelChoice
from services.evaluation.run_contracts import Question, QuestionSet, QuestionSetId, QuestionSource
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, SegmentId

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class GenerationInput:
    name: str
    app_id: AppId
    knowledge_base_ids: tuple[KnowledgeBaseId, ...]
    questions: int
    kinds: tuple[QuestionKind, ...]
    model: ModelChoice
    document_ids: tuple[DocumentId, ...] | None = None
    """None takes every document of the knowledge bases."""


@dataclass(frozen=True, slots=True)
class PlannedQuestion:
    segment_id: SegmentId
    kind: QuestionKind


@dataclass(frozen=True, slots=True)
class NewGeneration:
    app_id: AppId
    model: ModelChoice
    wanted: int
    plan: tuple[PlannedQuestion, ...]
    """More tries than questions wanted, since some give none."""


@dataclass(frozen=True, slots=True)
class GenerationJob:
    """What is left of a generation that is under way."""

    app_id: AppId
    model: ModelChoice
    missing: int
    """Questions still wanted."""
    next: int
    """Tries behind it."""
    plan: tuple[PlannedQuestion, ...]
    """The tries left."""
    questions: tuple[str, ...]
    """The ones the set has."""


@dataclass(frozen=True, slots=True)
class Passage:
    segment_id: SegmentId
    document_name: str
    heading: str
    content: str


@dataclass(frozen=True, slots=True)
class PassageScope:
    """A knowledge base with the conditions the agent searches it with, `today` already resolved."""

    knowledge_base_id: KnowledgeBaseId
    conditions: tuple[PropertyCondition, ...] = ()


@dataclass(frozen=True, slots=True)
class GeneratedQuestion:
    question: Question
    source: QuestionSource


@dataclass(frozen=True, slots=True)
class Tried:
    """What a few tries gave."""

    tries: int
    questions: tuple[GeneratedQuestion, ...]
    usage: JudgeUsage


@dataclass(frozen=True, slots=True)
class Reply[T]:
    value: T
    usage: JudgeUsage


# ---------- ports ----------


class QuestionWriter(Protocol):
    """Two kinds of model calls. Both raise `ScoringCallError` when the provider fails for good."""

    def write(
        self, model: JudgeModel, kind: QuestionKind, passage: Passage, agent_prompt: str
    ) -> Reply[Question | None]:
        """None when the passage gives no usable question or the model did not answer in the asked form."""
        ...

    def check(self, model: JudgeModel, kind: QuestionKind, question: Question, passages: Sequence[str]) -> Reply[bool]:
        """Whether the question can be understood alone and the passages support its answer. For an out-of-scope
        question: whether the passages do not answer it."""
        ...


class PassageSource(Protocol):
    """Every call is scoped by `workspace_id`."""

    def has_documents(
        self, workspace_id: WorkspaceId, bases: Sequence[KnowledgeBaseId], documents: Sequence[DocumentId]
    ) -> bool:
        """Whether every document is in one of the knowledge bases."""
        ...

    def pick(
        self,
        workspace_id: WorkspaceId,
        scopes: Sequence[PassageScope],
        documents: Sequence[DocumentId] | None,
        limit: int,
    ) -> list[SegmentId]:
        """Passages the agent can find that are long enough to ask about: random, and spread over the documents."""
        ...

    def read(self, workspace_id: WorkspaceId, segment_ids: Sequence[SegmentId]) -> Mapping[SegmentId, Passage]:
        """Without the ones deleted or disabled since they were picked."""
        ...


class QuestionGenerationStore(Protocol):
    """Every call is scoped by `workspace_id`; another workspace's ids behave as missing."""

    def create(self, workspace_id: WorkspaceId, name: str, new: NewGeneration, *, max_active: int) -> QuestionSet:
        """Raises `QuestionSetNameTakenError` or `TooManyEvaluationsError`: it counts as a running evaluation."""
        ...

    def job(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> GenerationJob | None:
        """None when the set is not being generated any more."""
        ...

    def save(self, workspace_id: WorkspaceId, set_id: QuestionSetId, tried: Tried) -> None:
        """Add the questions and move on in the plan, in one step. A set that was stopped meanwhile gets no more
        questions, but the calls are counted."""
        ...

    def finish(self, workspace_id: WorkspaceId, set_id: QuestionSetId, error_code: str | None = None) -> None:
        """To review, or failed when there is no question. Does nothing once it ended."""
        ...

    def accept(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        """A reviewed set may be used. Does nothing for any other set."""
        ...


class GenerationLock(Protocol):
    def hold(self, set_id: QuestionSetId) -> AbstractContextManager[bool]:
        """Whether this worker now holds the set. Expires on its own after the worker died."""
        ...


class GenerationQueue(Protocol):
    def enqueue(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None: ...
