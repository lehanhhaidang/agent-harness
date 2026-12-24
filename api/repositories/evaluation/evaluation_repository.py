"""SQL implementation of `EvaluationStore`. Every statement filters by `workspace_id`."""

import secrets
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, type_coerce, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, load_only, sessionmaker

from enums.deployments import DeploymentKind
from enums.evaluation import ACTIVE_EVALUATIONS, AnswerStatus, EvaluationStatus, MetricName, ScoreProblem
from enums.providers import ProviderErrorKind
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from libs.clock import utcnow
from models import (
    App,
    Conversation,
    Deployment,
    EndUser,
    EvaluationAnswer,
    EvaluationDatasetRow,
    EvaluationRun,
)
from repositories.evaluation.room import check_room
from services.chat.contracts import Owner
from services.evaluation.contracts import JudgeUsage, MetricProblem, ModelChoice, Verdict
from services.evaluation.run_contracts import (
    AnswerId,
    AnswerResult,
    ClaimedAnswer,
    Counts,
    Evaluation,
    EvaluationActiveError,
    EvaluationAgentNotFoundError,
    EvaluationId,
    EvaluationNotFoundError,
    NewEvaluation,
    Page,
    StoredAnswer,
    Variant,
    conversation_scope,
)

TECHNICAL_SUBJECT = "evaluation"
CHANNEL_NAME = "Evaluations"
CODE_BYTES = 16
MAX_ATTEMPTS = 2
INTERRUPTED = "interrupted"
"""Its workers died while they answered it."""


class SqlEvaluationStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def channel(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[Owner, str]:
        """Created on first use under a lock on the agent's row. Agents the harness manages itself are not offered."""
        with self._sessions.begin() as session:
            app = session.scalar(
                select(App)
                .where(App.workspace_id == workspace_id, App.id == app_id, App.managed.is_(None))
                .with_for_update()
            )
            if app is None:
                raise EvaluationAgentNotFoundError
            deployment_id, end_user_id = _channel(session, workspace_id, app.id)
            owner = Owner(workspace_id, app_id, DeploymentId(deployment_id), EndUserId(end_user_id))
            return owner, app.name

    def create(self, workspace_id: WorkspaceId, new: NewEvaluation, *, max_active: int) -> EvaluationId:
        with self._sessions.begin() as session:
            check_room(session, workspace_id, max_active)
            run = EvaluationRun(
                workspace_id=workspace_id,
                dataset_id=new.question_set.id,
                dataset_name=new.question_set.name,
                app_id=new.app_id,
                app_name=new.app_name,
                variants=[
                    {"prompt": v.prompt, "provider": v.model.provider, "model": v.model.model} for v in new.variants
                ],
                metrics=[*new.metrics],
                judge_provider=new.judge.provider if new.judge else None,
                judge_model=new.judge.model if new.judge else None,
                embedding_provider=new.embedding.provider if new.embedding else None,
                embedding_model=new.embedding.model if new.embedding else None,
                use_tools=new.use_tools,
                criteria=[*new.criteria],
            )
            session.add(run)
            session.flush()
            rows = session.scalars(
                select(EvaluationDatasetRow)
                .where(
                    EvaluationDatasetRow.workspace_id == workspace_id,
                    EvaluationDatasetRow.dataset_id == new.question_set.id,
                )
                .order_by(EvaluationDatasetRow.position)
            ).all()
            session.add_all(
                EvaluationAnswer(
                    workspace_id=workspace_id,
                    run_id=run.id,
                    position=position,
                    variant=variant,
                    question=row.question,
                    expected_answer=row.expected_answer,
                    criterion=row.criterion,
                )
                # Numbered again: a set has gaps where questions were removed.
                for position, row in enumerate(rows, start=1)
                for variant in range(len(new.variants))
            )
            return EvaluationId(run.id)

    def newest(self, workspace_id: WorkspaceId, limit: int) -> list[Evaluation]:
        statement = (
            select(EvaluationRun)
            .where(EvaluationRun.workspace_id == workspace_id)
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id)
            .limit(limit)
        )
        with self._sessions() as session:
            runs = session.scalars(statement).all()
            counts = _counts(session, workspace_id, [run.id for run in runs])
            return [_record(run, counts.get(run.id, Counts())) for run in runs]

    def get(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> Evaluation:
        with self._sessions() as session:
            run = _load(session, workspace_id, evaluation_id)
            return _record(run, _counts(session, workspace_id, [run.id]).get(run.id, Counts()))

    def answers(
        self, workspace_id: WorkspaceId, evaluation_id: EvaluationId, page: Page | None = None
    ) -> list[StoredAnswer]:
        statement = (
            select(EvaluationAnswer)
            .where(*_answers_of(workspace_id, evaluation_id))
            .order_by(EvaluationAnswer.position, EvaluationAnswer.variant)
        )
        if page is not None:
            statement = statement.where(EvaluationAnswer.position.in_(_page(workspace_id, evaluation_id, page)))
        with self._sessions() as session:
            return [
                StoredAnswer(
                    id=AnswerId(row.id),
                    position=row.position,
                    variant=row.variant,
                    question=row.question,
                    expected_answer=row.expected_answer,
                    status=row.status,
                    result=_result(row, answer=row.answer, contexts=tuple(row.contexts), tools=tuple(row.tools)),
                    criterion=row.criterion,
                )
                for row in session.scalars(statement)
            ]

    def scores(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> list[StoredAnswer]:
        statement = (
            select(EvaluationAnswer)
            .where(*_answers_of(workspace_id, evaluation_id))
            .options(
                load_only(
                    EvaluationAnswer.position,
                    EvaluationAnswer.variant,
                    EvaluationAnswer.status,
                    EvaluationAnswer.scores,
                    EvaluationAnswer.problems,
                    EvaluationAnswer.criterion,
                    EvaluationAnswer.verdicts,
                    EvaluationAnswer.error_code,
                    EvaluationAnswer.input_tokens,
                    EvaluationAnswer.output_tokens,
                    EvaluationAnswer.latency_ms,
                    raiseload=True,
                )
            )
        )
        with self._sessions() as session:
            return [
                StoredAnswer(
                    id=AnswerId(row.id),
                    position=row.position,
                    variant=row.variant,
                    question="",
                    expected_answer=None,
                    status=row.status,
                    result=_result(row),
                    criterion=row.criterion,
                )
                for row in session.scalars(statement)
            ]

    def resume(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId, *, max_active: int) -> bool:
        with self._sessions.begin() as session:
            run = _load(session, workspace_id, evaluation_id, lock=True)
            if run.status in ACTIVE_EVALUATIONS:
                raise EvaluationActiveError("The evaluation is still running.")
            session.execute(
                update(EvaluationAnswer)
                .where(*_answers_of(workspace_id, evaluation_id), EvaluationAnswer.status == AnswerStatus.FAILED)
                .values(status=AnswerStatus.PENDING, attempts=0, error_code=None, updated_at=utcnow())
            )
            waiting = session.scalar(
                select(func.count())
                .select_from(EvaluationAnswer)
                .where(*_answers_of(workspace_id, evaluation_id), EvaluationAnswer.status != AnswerStatus.DONE)
            )
            if not waiting:
                return False
            check_room(session, workspace_id, max_active)
            run.status, run.error_code, run.finished_at = EvaluationStatus.PENDING, None, None
            run.updated_at = utcnow()
            return True

    def delete(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        with self._sessions.begin() as session:
            run = _load(session, workspace_id, evaluation_id, lock=True)
            if run.status in ACTIVE_EVALUATIONS:
                raise EvaluationActiveError
            session.execute(_conversations(workspace_id, evaluation_id))
            session.delete(run)

    def claim(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId, limit: int) -> list[ClaimedAnswer]:
        now = utcnow()
        mine = _answers_of(workspace_id, evaluation_id)
        with self._sessions.begin() as session:
            run = _load(session, workspace_id, evaluation_id, lock=True)
            if run.status not in ACTIVE_EVALUATIONS:
                return []
            run.status, run.updated_at = EvaluationStatus.RUNNING, now
            # The caller holds the lock, so an answer still being made belongs to a worker that died.
            left_behind = and_(*mine, EvaluationAnswer.status == AnswerStatus.RUNNING)
            session.execute(
                update(EvaluationAnswer)
                .where(left_behind, EvaluationAnswer.attempts >= MAX_ATTEMPTS)
                .values(status=AnswerStatus.FAILED, error_code=INTERRUPTED, updated_at=now)
            )
            rows = session.scalars(
                select(EvaluationAnswer)
                .where(or_(left_behind, and_(*mine, EvaluationAnswer.status == AnswerStatus.PENDING)))
                .order_by(EvaluationAnswer.position, EvaluationAnswer.variant)
                .limit(limit)
            ).all()
            for row in rows:
                row.status, row.attempts, row.updated_at = AnswerStatus.RUNNING, row.attempts + 1, now
            return [ClaimedAnswer(AnswerId(r.id), r.variant, r.question, r.expected_answer, r.criterion) for r in rows]

    def save(
        self,
        workspace_id: WorkspaceId,
        evaluation_id: EvaluationId,
        results: Mapping[AnswerId, AnswerResult],
        usage: JudgeUsage,
    ) -> bool:
        now = utcnow()
        with self._sessions.begin() as session:
            try:
                run = _load(session, workspace_id, evaluation_id, lock=True)
            except EvaluationNotFoundError:
                return False
            run.judge_requests += usage.requests
            run.judge_input_tokens += usage.input_tokens
            run.judge_output_tokens += usage.output_tokens
            run.updated_at = now
            rows = session.scalars(
                select(EvaluationAnswer).where(
                    *_answers_of(workspace_id, evaluation_id), EvaluationAnswer.id.in_(results)
                )
            )
            for row in rows:
                _store(row, results[AnswerId(row.id)])
                row.updated_at = now
            return True

    def finish(
        self,
        workspace_id: WorkspaceId,
        evaluation_id: EvaluationId,
        status: EvaluationStatus,
        error_code: str | None = None,
    ) -> None:
        now = utcnow()
        with self._sessions.begin() as session:
            session.execute(
                update(EvaluationRun)
                .where(
                    EvaluationRun.workspace_id == workspace_id,
                    EvaluationRun.id == evaluation_id,
                    EvaluationRun.status.in_(ACTIVE_EVALUATIONS),
                )
                .values(status=status, error_code=error_code, finished_at=now, updated_at=now)
            )

    def forget_conversations(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        with self._sessions.begin() as session:
            session.execute(_conversations(workspace_id, evaluation_id))


def _answers_of(workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> tuple[ColumnElement[bool], ...]:
    return (EvaluationAnswer.workspace_id == workspace_id, EvaluationAnswer.run_id == evaluation_id)


def _page(workspace_id: WorkspaceId, evaluation_id: EvaluationId, page: Page) -> Any:
    """The positions of the questions on this page, with all their variants when one of them matches."""
    positions = select(EvaluationAnswer.position).where(*_answers_of(workspace_id, evaluation_id)).distinct()
    if page.failed_criteria:
        positions = positions.where(type_coerce(EvaluationAnswer.verdicts, JSONB).contains([{"passed": False}]))
    return positions.order_by(EvaluationAnswer.position).offset(page.offset).limit(page.limit)


def _conversations(workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> Any:
    channels = select(Deployment.id).where(
        Deployment.workspace_id == workspace_id, Deployment.kind == DeploymentKind.EVALUATION
    )
    return delete(Conversation).where(
        Conversation.workspace_id == workspace_id,
        Conversation.deployment_id.in_(channels),
        Conversation.scope == conversation_scope(evaluation_id),
    )


def _load(
    session: Session, workspace_id: WorkspaceId, evaluation_id: EvaluationId, *, lock: bool = False
) -> EvaluationRun:
    statement = select(EvaluationRun).where(
        EvaluationRun.workspace_id == workspace_id, EvaluationRun.id == evaluation_id
    )
    run = session.scalar(statement.with_for_update() if lock else statement)
    if run is None:
        raise EvaluationNotFoundError
    return run


def _counts(session: Session, workspace_id: WorkspaceId, run_ids: Sequence[UUID]) -> dict[UUID, Counts]:
    rows = session.execute(
        select(EvaluationAnswer.run_id, EvaluationAnswer.status, func.count())
        .where(EvaluationAnswer.workspace_id == workspace_id, EvaluationAnswer.run_id.in_(run_ids))
        .group_by(EvaluationAnswer.run_id, EvaluationAnswer.status)
    ).all()
    found: dict[UUID, dict[AnswerStatus, int]] = {}
    for run_id, status, number in rows:
        found.setdefault(run_id, {})[status] = number
    return {
        run_id: Counts(
            waiting=n.get(AnswerStatus.PENDING, 0) + n.get(AnswerStatus.RUNNING, 0),
            done=n.get(AnswerStatus.DONE, 0),
            failed=n.get(AnswerStatus.FAILED, 0),
        )
        for run_id, n in found.items()
    }


def _store(row: EvaluationAnswer, result: AnswerResult) -> None:
    row.status = AnswerStatus.DONE if result.error_code is None else AnswerStatus.FAILED
    row.answer = result.answer
    row.contexts = [*result.contexts]
    row.tools = [*result.tools]
    row.scores = {metric.value: value for metric, value in (result.scores or {}).items()}
    row.problems = [
        {"metric": p.metric.value, "problem": p.problem.value, "error_kind": p.error_kind} for p in result.problems
    ]
    row.verdicts = [
        {"criterion": v.criterion, "passed": v.passed, "reason": v.reason, "problem": v.problem}
        for v in result.verdicts
    ]
    row.error_code = result.error_code
    row.input_tokens = result.input_tokens
    row.output_tokens = result.output_tokens
    row.latency_ms = result.latency_ms


def _result(
    row: EvaluationAnswer, *, answer: str = "", contexts: tuple[str, ...] = (), tools: tuple[str, ...] = ()
) -> AnswerResult:
    return AnswerResult(
        answer=answer,
        contexts=contexts,
        tools=tools,
        scores={MetricName(name): value for name, value in row.scores.items()},
        problems=tuple(
            MetricProblem(
                MetricName(p["metric"]),
                ScoreProblem(p["problem"]),
                ProviderErrorKind(p["error_kind"]) if p["error_kind"] else None,
            )
            for p in row.problems
        ),
        verdicts=tuple(
            Verdict(v["criterion"], v["passed"], v["reason"], ScoreProblem(v["problem"]) if v["problem"] else None)
            for v in row.verdicts
        ),
        error_code=row.error_code,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        latency_ms=row.latency_ms,
    )


def _record(run: EvaluationRun, counts: Counts) -> Evaluation:
    return Evaluation(
        id=EvaluationId(run.id),
        question_set_name=run.dataset_name,
        app_id=AppId(run.app_id) if run.app_id else None,
        app_name=run.app_name,
        variants=tuple(Variant(v["prompt"], ModelChoice(v["provider"], v["model"])) for v in run.variants),
        metrics=tuple(MetricName(name) for name in run.metrics),
        criteria=tuple(run.criteria),
        judge=_choice(run.judge_provider, run.judge_model),
        embedding=_choice(run.embedding_provider, run.embedding_model),
        use_tools=run.use_tools,
        status=run.status,
        error_code=run.error_code,
        counts=counts,
        judge_usage=JudgeUsage(run.judge_requests, run.judge_input_tokens, run.judge_output_tokens),
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


def _choice(provider: str | None, model: str | None) -> ModelChoice | None:
    return ModelChoice(provider, model) if provider and model else None


def _channel(session: Session, workspace_id: WorkspaceId, app_id: UUID) -> tuple[UUID, UUID]:
    deployment = session.scalar(
        select(Deployment).where(
            Deployment.workspace_id == workspace_id,
            Deployment.app_id == app_id,
            Deployment.kind == DeploymentKind.EVALUATION,
        )
    )
    if deployment is None:
        deployment = Deployment(
            workspace_id=workspace_id,
            app_id=app_id,
            kind=DeploymentKind.EVALUATION,
            name=CHANNEL_NAME,
            code=secrets.token_urlsafe(CODE_BYTES),
            history_enabled=False,
        )
        session.add(deployment)
        session.flush()
    end_user_id = session.scalar(
        select(EndUser.id).where(EndUser.deployment_id == deployment.id, EndUser.subject == TECHNICAL_SUBJECT)
    )
    if end_user_id is None:
        end_user = EndUser(
            workspace_id=workspace_id,
            app_id=app_id,
            deployment_id=deployment.id,
            subject=TECHNICAL_SUBJECT,
            is_anonymous=False,
            last_seen_at=utcnow(),
        )
        session.add(end_user)
        session.flush()
        end_user_id = end_user.id
    return deployment.id, end_user_id
