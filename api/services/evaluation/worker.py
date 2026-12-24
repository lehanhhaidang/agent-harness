"""Work through an evaluation, a few answers at a time (spec P7-02, item 4).

Invariants:
- One worker at a time holds an evaluation, so no answer is asked for twice at once.
- A stopped or deleted evaluation gets no new answers; the ones being made are finished.
- A model that is not usable any more ends the evaluation before another answer is paid for.
"""

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, replace
from enum import StrEnum

from enums.evaluation import ACTIVE_EVALUATIONS, EvaluationStatus
from libs.caller import WorkspaceId
from services.chat.contracts import Owner
from services.evaluation.agent_answers import AgentAnswers
from services.evaluation.contracts import EvaluationRow, InvalidEvaluationRequestError, JudgeUsage, ScoringRequest
from services.evaluation.run_contracts import (
    AnswerId,
    AnswerResult,
    ClaimedAnswer,
    Evaluation,
    EvaluationAgentNotFoundError,
    EvaluationId,
    EvaluationLock,
    EvaluationNotFoundError,
    EvaluationQueue,
    EvaluationStore,
    conversation_scope,
)
from services.evaluation.service import EvaluationService

logger = logging.getLogger(__name__)

AGENT_DELETED = "agent_deleted"
SCORING_FAILED = "scoring_failed"
UNEXPECTED = "internal_error"


class Progress(StrEnum):
    MORE = "more"
    DONE = "done"
    BUSY = "busy"
    """Another worker holds the evaluation; it may have died."""


@dataclass(frozen=True, slots=True)
class EvaluationWorker:
    store: EvaluationStore
    agents: AgentAnswers
    scoring: EvaluationService
    lock: EvaluationLock
    queue: EvaluationQueue
    parallel: int

    def advance(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> Progress:
        with self.lock.hold(evaluation_id) as held:
            return self._advance(workspace_id, evaluation_id) if held else Progress.BUSY

    def fail_unexpectedly(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        self.store.finish(workspace_id, evaluation_id, EvaluationStatus.FAILED, UNEXPECTED)

    def _advance(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> Progress:
        try:
            evaluation = self.store.get(workspace_id, evaluation_id)
        except EvaluationNotFoundError:
            return Progress.DONE
        owner = self._ready(workspace_id, evaluation) if evaluation.status in ACTIVE_EVALUATIONS else None
        if owner is None:
            return Progress.DONE
        claimed = self.store.claim(workspace_id, evaluation_id, self.parallel)
        if not claimed:
            self.store.finish(workspace_id, evaluation_id, EvaluationStatus.COMPLETED)
            return Progress.DONE
        answered = self._answer(owner, evaluation, claimed)
        results, usage = self._score(workspace_id, evaluation, claimed, answered)
        if not self.store.save(workspace_id, evaluation_id, results, usage):
            self.store.forget_conversations(workspace_id, evaluation_id)
            return Progress.DONE
        return Progress.MORE

    def _ready(self, workspace_id: WorkspaceId, evaluation: Evaluation) -> Owner | None:
        """The channel to ask on. None, with the evaluation failed, when its agent or a scoring model is gone."""
        try:
            self.scoring.check(workspace_id, _scoring(evaluation))
            if evaluation.app_id is None:
                raise EvaluationAgentNotFoundError
            return self.store.channel(workspace_id, evaluation.app_id)[0]
        except InvalidEvaluationRequestError as error:
            code = error.code
        except EvaluationAgentNotFoundError:
            code = AGENT_DELETED
        self.store.finish(workspace_id, evaluation.id, EvaluationStatus.FAILED, code)
        return None

    def _answer(
        self, owner: Owner, evaluation: Evaluation, claimed: Sequence[ClaimedAnswer]
    ) -> dict[AnswerId, AnswerResult]:
        def ask(item: ClaimedAnswer) -> AnswerResult:
            return self.agents.ask(
                owner,
                conversation_scope(evaluation.id),
                evaluation.variants[item.variant],
                item.question,
                use_tools=evaluation.use_tools,
            )

        with ThreadPoolExecutor(max_workers=len(claimed), thread_name_prefix="evaluation") as pool:
            asked = [pool.submit(copy_context().run, ask, item) for item in claimed]
            return {item.id: future.result() for item, future in zip(claimed, asked, strict=True)}

    def _score(
        self,
        workspace_id: WorkspaceId,
        evaluation: Evaluation,
        claimed: Sequence[ClaimedAnswer],
        answered: dict[AnswerId, AnswerResult],
    ) -> tuple[dict[AnswerId, AnswerResult], JudgeUsage]:
        """The results with their scores. Failed answers are kept as they are and cost no judge call."""
        good = [item for item in claimed if answered[item.id].error_code is None]
        rows = [
            EvaluationRow(
                question=item.question,
                answer=answered[item.id].answer,
                contexts=answered[item.id].contexts,
                expected_answer=item.expected_answer,
                tools=answered[item.id].tools,
                criterion=item.criterion,
            )
            for item in good
        ]
        try:
            scored = self.scoring.score(workspace_id, rows, _scoring(evaluation))
        except Exception:
            logger.exception("scoring answers of evaluation %s failed", evaluation.id)
            failed = {item.id: replace(answered[item.id], error_code=SCORING_FAILED) for item in good}
            return {**answered, **failed}, JudgeUsage()
        with_scores = {
            item.id: replace(answered[item.id], scores=row.scores, problems=row.problems, verdicts=row.verdicts)
            for item, row in zip(good, scored.rows, strict=True)
        }
        return {**answered, **with_scores}, scored.judge_usage


def _scoring(evaluation: Evaluation) -> ScoringRequest:
    # A judge was only kept when a metric or a criterion needs it, maybe that of a question scored another time.
    return ScoringRequest(
        evaluation.metrics,
        evaluation.judge,
        evaluation.embedding,
        evaluation.criteria,
        own_criteria=evaluation.judge is not None,
    )
