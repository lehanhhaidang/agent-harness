"""Generate a question set from an agent's documents (spec P7-05a).

One try takes a passage and a kind: a model writes a question with its answer, then a second call checks it. What
fails is dropped, never rewritten, and the next try takes its place.

Invariants:
- At most `TRIES_PER_QUESTION` tries per question wanted, and two model calls per try, before retries.
- One worker at a time holds a set. Questions and the place in the plan are saved together, so a try is only
  repeated when its worker died before saving.
- Generated questions cannot be used by an evaluation until an admin accepted the set.
"""

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from datetime import datetime
from math import ceil, lcm

from domain.knowledge.properties import resolve_today
from enums.evaluation import QuestionKind
from enums.providers import ProviderErrorKind
from libs.caller import AdminCaller, AppId, WorkspaceId
from libs.clock import utcnow
from services.chat.contracts import ChatConfigSource, ChatNotConfiguredError
from services.evaluation.contracts import (
    InvalidEvaluationRequestError,
    JudgeModel,
    JudgeUsage,
    ScoringCallError,
)
from services.evaluation.generation_contracts import (
    GeneratedQuestion,
    GenerationInput,
    GenerationJob,
    GenerationLock,
    GenerationQueue,
    NewGeneration,
    Passage,
    PassageScope,
    PassageSource,
    PlannedQuestion,
    QuestionGenerationStore,
    QuestionWriter,
    Tried,
)
from services.evaluation.question_files import checked_question
from services.evaluation.run_contracts import (
    EvaluationAgentNotFoundError,
    EvaluationStore,
    InvalidEvaluationError,
    KnowledgeEmptyError,
    Question,
    QuestionSet,
    QuestionSetId,
    QuestionSetStore,
    QuestionSource,
)
from services.evaluation.runs import set_name
from services.evaluation.service import EvaluationService
from services.evaluation.worker import AGENT_DELETED, UNEXPECTED, Progress
from services.knowledge.contracts import SegmentId
from services.providers.contracts import ModelNotAvailableError
from services.retrieval.contracts import AppKnowledgeSource, KnowledgeBases, Requester
from services.retrieval.service import RetrievalService

logger = logging.getLogger(__name__)

TRIES_PER_QUESTION = 1.5
MAX_PASSAGE_CHARS = 4_000
MAX_AGENT_PROMPT_CHARS = 2_000
MAX_SOURCE_CHARS = 2_000
CHECKED_RESULTS = 5
"""Search results an out-of-scope question is checked against."""
MODEL_NOT_AVAILABLE = "model_not_available"


@dataclass(frozen=True, slots=True)
class QuestionGenerationService:
    store: QuestionGenerationStore
    question_sets: QuestionSetStore
    evaluations: EvaluationStore
    passages: PassageSource
    apps: AppKnowledgeSource
    knowledge_bases: KnowledgeBases
    models: EvaluationService
    queue: GenerationQueue
    max_questions: Callable[[], int]
    max_active: Callable[[], int]
    clock: Callable[[], datetime] = utcnow

    def start(self, caller: AdminCaller, wanted: GenerationInput) -> QuestionSet:
        """Everything that can be wrong is checked first, so a refused generation costs nothing.

        Raises `EvaluationsError`, `InvalidEvaluationRequestError`, or `ModelNotAvailableError`.
        """
        workspace_id = caller.workspace_id
        name = set_name(wanted.name)
        kinds = tuple(dict.fromkeys(wanted.kinds))
        most = self.max_questions()
        if not 1 <= wanted.questions <= most:
            raise InvalidEvaluationError(f"Ask for between 1 and {most} questions.")
        if not kinds:
            raise InvalidEvaluationError("Choose at least one kind of question.")
        self.models.model(workspace_id, wanted.model)
        self.evaluations.channel(workspace_id, wanted.app_id)
        scopes = self._scopes(workspace_id, wanted)
        if wanted.document_ids is not None:
            bases = [scope.knowledge_base_id for scope in scopes]
            if not wanted.document_ids or not self.passages.has_documents(workspace_id, bases, wanted.document_ids):
                raise InvalidEvaluationError("Choose documents of the chosen knowledge bases.")
        tries = ceil(wanted.questions * TRIES_PER_QUESTION)
        picked = self.passages.pick(workspace_id, scopes, wanted.document_ids, tries)
        if not picked:
            raise KnowledgeEmptyError
        new = NewGeneration(wanted.app_id, wanted.model, wanted.questions, plan(picked, kinds, tries))
        created = self.store.create(workspace_id, name, new, max_active=self.max_active())
        self.queue.enqueue(workspace_id, created.id)
        return created

    def stop(self, caller: AdminCaller, set_id: QuestionSetId) -> QuestionSet:
        """The questions so far are kept for review. Does nothing once it ended."""
        self.store.finish(caller.workspace_id, set_id)
        return self.question_sets.get(caller.workspace_id, set_id)

    def accept(self, caller: AdminCaller, set_id: QuestionSetId) -> QuestionSet:
        """Evaluations may use the set from now on."""
        self.store.accept(caller.workspace_id, set_id)
        return self.question_sets.get(caller.workspace_id, set_id)

    def _scopes(self, workspace_id: WorkspaceId, wanted: GenerationInput) -> list[PassageScope]:
        """Only what the agent itself can find: its own bases, with the conditions its searches apply."""
        knowledge = self.apps.get_app_knowledge(workspace_id, wanted.app_id)
        chosen = tuple(dict.fromkeys(wanted.knowledge_base_ids))
        if not chosen or not set(chosen) <= set(knowledge.knowledge_base_ids):
            raise InvalidEvaluationError("Choose knowledge bases that the agent uses.")
        scopes = []
        for kb_id in chosen:
            kb = self.knowledge_bases.get_knowledge_base(workspace_id, kb_id)
            if kb.settings.external is not None:
                raise InvalidEvaluationError(f"{kb.settings.name} is external: its passages are not stored here.")
            conditions = resolve_today(kb.property_fields, knowledge.filters.get(kb_id, ()), self.clock().date())
            scopes.append(PassageScope(kb_id, conditions))
        return scopes


def plan(passages: Sequence[SegmentId], kinds: Sequence[QuestionKind], tries: int) -> tuple[PlannedQuestion, ...]:
    """Kinds take turns. A passage comes back only once all were used, and never with the same kind."""
    count = min(tries, len(passages) * len(kinds))
    # Both turn together, so after this many tries the same pairs would come again; from there passages move by one.
    period = lcm(len(passages), len(kinds))
    return tuple(
        PlannedQuestion(passages[(at + at // period) % len(passages)], kinds[at % len(kinds)]) for at in range(count)
    )


@dataclass(frozen=True, slots=True)
class _Outcome:
    question: GeneratedQuestion | None = None
    usage: JudgeUsage = JudgeUsage()
    error: ProviderErrorKind | None = None


@dataclass(frozen=True, slots=True)
class _Work:
    workspace_id: WorkspaceId
    app_id: AppId
    model: JudgeModel
    agent_prompt: str
    known: frozenset[str]
    """Questions of the set, compared without case and spacing."""


@dataclass(frozen=True, slots=True)
class QuestionGenerationWorker:
    store: QuestionGenerationStore
    evaluations: EvaluationStore
    passages: PassageSource
    writer: QuestionWriter
    search: RetrievalService
    models: EvaluationService
    agents: ChatConfigSource
    lock: GenerationLock
    queue: GenerationQueue
    parallel: int

    def advance(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> Progress:
        with self.lock.hold(set_id) as held:
            return self._advance(workspace_id, set_id) if held else Progress.BUSY

    def fail_unexpectedly(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        self.store.finish(workspace_id, set_id, UNEXPECTED)

    def _advance(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> Progress:
        job = self.store.job(workspace_id, set_id)
        if job is None:
            return Progress.DONE
        # Never more tries than questions missing, so no question is paid for and thrown away.
        tries = job.plan[: min(self.parallel, job.missing)]
        if not tries:
            self.store.finish(workspace_id, set_id)
            return Progress.DONE
        work = self._ready(workspace_id, set_id, job)
        if work is None:
            return Progress.DONE
        outcomes = self._try(work, tries)
        self.store.save(workspace_id, set_id, _tried(outcomes))
        error = next((o.error for o in outcomes if o.error is not None), None)
        if error is not None:
            self.store.finish(workspace_id, set_id, error.value)
            return Progress.DONE
        return Progress.MORE

    def _ready(self, workspace_id: WorkspaceId, set_id: QuestionSetId, job: GenerationJob) -> _Work | None:
        """None, with the generation ended, when the agent or the model is gone."""
        try:
            model = self.models.model(workspace_id, job.model)
            owner, _ = self.evaluations.channel(workspace_id, job.app_id)
        except InvalidEvaluationRequestError as error:
            code: str = error.code
        except ModelNotAvailableError:
            code = MODEL_NOT_AVAILABLE
        except EvaluationAgentNotFoundError:
            code = AGENT_DELETED
        else:
            try:
                prompt = self.agents.resolve(owner).prompt_template
            except ChatNotConfiguredError:
                prompt = ""  # It only tells who asks, so an unfinished agent will do.
            known = frozenset(_same(question) for question in job.questions)
            return _Work(workspace_id, job.app_id, model, prompt[:MAX_AGENT_PROMPT_CHARS], known)
        self.store.finish(workspace_id, set_id, code)
        return None

    def _try(self, work: _Work, tries: Sequence[PlannedQuestion]) -> list[_Outcome]:
        passages = self.passages.read(work.workspace_id, [item.segment_id for item in tries])
        with ThreadPoolExecutor(max_workers=len(tries), thread_name_prefix="questions") as pool:
            asked = [
                pool.submit(copy_context().run, self._one, work, item.kind, passages.get(item.segment_id))
                for item in tries
            ]
            return [future.result() for future in asked]

    def _one(self, work: _Work, kind: QuestionKind, passage: Passage | None) -> _Outcome:
        if passage is None:
            return _Outcome()
        usage = JudgeUsage()
        try:
            shown = Passage(
                passage.segment_id, passage.document_name, passage.heading, passage.content[:MAX_PASSAGE_CHARS]
            )
            written = self.writer.write(work.model, kind, shown, work.agent_prompt)
            usage = written.usage
            question = _usable(written.value)
            if question is None or _same(question.question) in work.known:
                return _Outcome(usage=usage)
            checked = self.writer.check(work.model, kind, question, self._evidence(work, kind, question, shown))
            usage = _sum([usage, checked.usage])
        except ScoringCallError as error:
            logger.warning("generating a question failed: %s", error)
            return _Outcome(usage=usage, error=error.kind)
        if not checked.value:
            return _Outcome(usage=usage)
        source = QuestionSource(kind, passage.document_name, passage.content[:MAX_SOURCE_CHARS])
        return _Outcome(GeneratedQuestion(question, source), usage)

    def _evidence(self, work: _Work, kind: QuestionKind, question: Question, passage: Passage) -> list[str]:
        """The passage itself, or for an out-of-scope question what the agent would find for it."""
        if kind is not QuestionKind.OUT_OF_SCOPE:
            return [passage.content]
        found = self.search.retrieve_for_app(work.workspace_id, work.app_id, Requester(), question.question)
        return [chunk.content[:MAX_PASSAGE_CHARS] for chunk in found.chunks[:CHECKED_RESULTS]]


def _usable(written: Question | None) -> Question | None:
    if written is None or not (written.expected_answer or "").strip():
        return None
    try:
        return checked_question(written.question, written.expected_answer)
    except InvalidEvaluationError:
        return None


def _tried(outcomes: Sequence[_Outcome]) -> Tried:
    """Tries made at the same time can give the same question; the first one stays."""
    questions: dict[str, GeneratedQuestion] = {}
    for outcome in outcomes:
        if outcome.question is not None:
            questions.setdefault(_same(outcome.question.question.question), outcome.question)
    return Tried(len(outcomes), tuple(questions.values()), _sum([outcome.usage for outcome in outcomes]))


def _same(question: str) -> str:
    return " ".join(question.lower().split())


def _sum(usages: Sequence[JudgeUsage]) -> JudgeUsage:
    return JudgeUsage(
        sum(u.requests for u in usages), sum(u.input_tokens for u in usages), sum(u.output_tokens for u in usages)
    )
