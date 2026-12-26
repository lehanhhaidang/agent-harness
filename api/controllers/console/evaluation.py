"""Question sets and evaluations of agents (specs P7-02, P7-05a, P7-09, and P7-10)."""

from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel, Field

from controllers.body_limits import UPLOAD_BODY_BYTES
from controllers.console.admission import AdminDep
from enums.evaluation import (
    AnswerStatus,
    EvaluationStatus,
    MetricGroup,
    MetricName,
    QuestionKind,
    QuestionSetStatus,
    ScoreProblem,
)
from extensions.dependencies import ServicesDep
from libs.caller import AppId
from services.chat.service import MAX_QUESTION_LENGTH
from services.evaluation.contracts import ModelChoice
from services.evaluation.generation_contracts import GenerationInput
from services.evaluation.question_files import MAX_ANSWER_LENGTH, MAX_FILE_BYTES
from services.evaluation.run_contracts import (
    MAX_CRITERIA,
    MAX_CRITERION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_PROMPT_LENGTH,
    MAX_VARIANTS,
    Evaluation,
    EvaluationId,
    EvaluationInput,
    Page,
    Question,
    QuestionId,
    QuestionSet,
    QuestionSetId,
    StoredAnswer,
    StoredQuestion,
    VariantInput,
)
from services.evaluation.summary import EvaluationSummary
from services.knowledge.app_knowledge import MAX_KNOWLEDGE_BASES_PER_APP
from services.knowledge.contracts import DocumentId, KnowledgeBaseId

router = APIRouter(prefix="/console/api/evaluation", tags=["evaluation"])

MAX_CHOSEN_DOCUMENTS = 200
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class EvaluationModelBody(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)

    def choice(self) -> ModelChoice:
        return ModelChoice(self.provider, self.model)

    @classmethod
    def of(cls, choice: ModelChoice | None) -> Self | None:
        return cls(provider=choice.provider, model=choice.model) if choice else None


class MetricResponse(BaseModel):
    name: MetricName
    group: MetricGroup
    needs_contexts: bool
    needs_expected_answer: bool
    needs_judge: bool
    needs_embedding: bool
    judge_calls: int = Field(description="About how many judge calls one answer takes.")


class GenerationResponse(BaseModel):
    wanted: int
    made: int
    skipped: int = Field(description="Tries that gave no usable question.")
    requests: int
    input_tokens: int
    output_tokens: int
    error_code: str | None


class QuestionSetResponse(BaseModel):
    id: UUID
    name: str
    questions: int
    with_expected_answer: int
    with_criterion: int
    created_at: datetime
    status: QuestionSetStatus = Field(description="An evaluation can only use a set that is `ready`.")
    generation: GenerationResponse | None = Field(description="Set when the questions were generated from documents.")


class UploadedQuestionSetResponse(QuestionSetResponse):
    ignored_columns: list[str]


class QuestionSetNameBody(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)


class QuestionBody(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    expected_answer: str | None = Field(default=None, max_length=MAX_ANSWER_LENGTH)
    criterion: str | None = Field(
        default=None, max_length=MAX_CRITERION_LENGTH, description="What the answer has to meet, in one sentence."
    )

    def question_text(self) -> Question:
        return Question(self.question, self.expected_answer, self.criterion)


class GenerateQuestionsBody(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    app_id: UUID
    knowledge_base_ids: list[UUID] = Field(min_length=1, max_length=MAX_KNOWLEDGE_BASES_PER_APP)
    document_ids: list[UUID] | None = Field(
        default=None, min_length=1, max_length=MAX_CHOSEN_DOCUMENTS, description="None takes every document."
    )
    questions: int = Field(ge=1)
    kinds: list[QuestionKind] = Field(min_length=1, max_length=len(QuestionKind))
    model: EvaluationModelBody


class QuestionSourceResponse(BaseModel):
    kind: QuestionKind
    document_name: str
    passage: str


class QuestionResponse(BaseModel):
    id: UUID
    question: str
    expected_answer: str | None
    criterion: str | None
    source: QuestionSourceResponse | None = Field(description="What a generated question was written from.")

    @classmethod
    def of(cls, record: StoredQuestion) -> Self:
        source = None
        if record.source is not None:
            source = QuestionSourceResponse(
                kind=record.source.kind, document_name=record.source.document_name, passage=record.source.passage
            )
        return cls(
            id=record.id,
            question=record.question,
            expected_answer=record.expected_answer,
            criterion=record.criterion,
            source=source,
        )


class QuestionSetDetailResponse(QuestionSetResponse):
    items: list[QuestionResponse]


class VariantBody(BaseModel):
    prompt: str | None = Field(
        default=None, max_length=MAX_PROMPT_LENGTH, description="None uses the agent's published prompt."
    )
    model: EvaluationModelBody | None = Field(default=None, description="None uses the agent's model.")


class StartEvaluationBody(BaseModel):
    question_set_id: UUID
    app_id: UUID
    variants: list[VariantBody] = Field(min_length=1, max_length=MAX_VARIANTS)
    metrics: list[MetricName] = Field(description="May be empty when there is a criterion to check.")
    criteria: list[str] = Field(
        default=[],
        description=f"Checked on every answer: up to {MAX_CRITERIA}, of {MAX_CRITERION_LENGTH} characters at most.",
    )
    judge: EvaluationModelBody | None = None
    embedding: EvaluationModelBody | None = None
    use_tools: bool = Field(default=True, description="Tools really run. False keeps only reading the knowledge.")


class EvaluationResponse(BaseModel):
    id: UUID
    question_set_name: str
    app_id: UUID | None
    app_name: str
    models: list[str]
    metrics: list[MetricName]
    status: EvaluationStatus
    error_code: str | None
    answers: int
    done: int
    failed: int
    created_at: datetime
    finished_at: datetime | None


class MetricMeanResponse(BaseModel):
    metric: MetricName
    mean: float | None
    scored: int


class VerdictCountResponse(BaseModel):
    criterion: int | None = Field(description="Index into `criteria`; null sums the criteria of single questions.")
    passed: int
    judged: int


class VariantSummaryResponse(BaseModel):
    prompt: str
    model: EvaluationModelBody
    means: list[MetricMeanResponse]
    verdicts: list[VerdictCountResponse]
    answered: int
    failed: int
    input_tokens: int
    output_tokens: int
    mean_latency_ms: int | None


class MetricComparisonResponse(BaseModel):
    """The second variant against the first, over questions where both have the score."""

    metric: MetricName
    compared: int
    difference: float | None
    better: int
    worse: int
    same: int


class VerdictComparisonResponse(BaseModel):
    """Over questions judged for both variants."""

    criterion: int | None = Field(description="Index into `criteria`; null sums the criteria of single questions.")
    compared: int
    better: int = Field(description="Only the second variant passed.")
    worse: int = Field(description="Only the first variant passed.")
    same: int


class EvaluationDetailResponse(EvaluationResponse):
    criteria: list[str]
    variants: list[VariantSummaryResponse]
    comparison: list[MetricComparisonResponse]
    criteria_comparison: list[VerdictComparisonResponse]
    failed_criteria: int = Field(description="Questions where an answer failed a criterion.")
    judge: EvaluationModelBody | None
    embedding: EvaluationModelBody | None
    use_tools: bool
    judge_requests: int
    judge_input_tokens: int
    judge_output_tokens: int


class MetricProblemResponse(BaseModel):
    metric: MetricName
    problem: ScoreProblem


class VerdictResponse(BaseModel):
    criterion: int | None = Field(description="Index into the evaluation's `criteria`; null is the question's own.")
    passed: bool | None = Field(description="Null when it could not be judged.")
    reason: str
    problem: ScoreProblem | None


class EvaluationAnswerResponse(BaseModel):
    status: AnswerStatus
    answer: str
    contexts: list[str]
    tools: list[str]
    scores: dict[MetricName, float]
    problems: list[MetricProblemResponse]
    verdicts: list[VerdictResponse]
    error_code: str | None
    latency_ms: int


class EvaluationRowsQuery(BaseModel):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=100)
    failed_criteria: bool = Field(
        default=False, description="Only questions where an answer failed a criterion; the offset counts those."
    )


class EvaluationRowResponse(BaseModel):
    position: int
    question: str
    expected_answer: str | None
    criterion: str | None
    answers: list[EvaluationAnswerResponse] = Field(description="One per variant, in order.")


@router.get("/metrics", response_model=list[MetricResponse])
def list_evaluation_metrics(_: AdminDep, services: ServicesDep) -> list[MetricResponse]:
    return [
        MetricResponse(
            name=m.name,
            group=m.group,
            needs_contexts=m.needs_contexts,
            needs_expected_answer=m.needs_expected_answer,
            needs_judge=m.needs_judge,
            needs_embedding=m.needs_embedding,
            judge_calls=m.judge_calls,
        )
        for m in services.evaluation.metrics()
    ]


@router.get("/template", response_class=Response)
def download_question_set_template(_: AdminDep, services: ServicesDep) -> Response:
    return _workbook(services.question_sets.template(), "questions.xlsx")


@router.get("/question-sets", response_model=list[QuestionSetResponse])
def list_question_sets(caller: AdminDep, services: ServicesDep) -> list[QuestionSetResponse]:
    return [QuestionSetResponse(**_question_set(s)) for s in services.question_sets.all(caller)]


@router.post(
    "/question-sets",
    response_model=UploadedQuestionSetResponse,
    status_code=status.HTTP_201_CREATED,
    max_body_size=UPLOAD_BODY_BYTES,
)
def upload_question_set(
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=1, max_length=MAX_NAME_LENGTH)],
    caller: AdminDep,
    services: ServicesDep,
) -> UploadedQuestionSetResponse:
    """An `.xlsx` or `.csv` file with a `question` column and optional `expected_answer` and `criteria` columns."""
    data = file.file.read(MAX_FILE_BYTES + 1)
    created, ignored = services.question_sets.upload(caller, name, file.filename or "", data)
    return UploadedQuestionSetResponse(**_question_set(created), ignored_columns=list(ignored))


@router.post("/question-sets/empty", response_model=QuestionSetResponse, status_code=status.HTTP_201_CREATED)
def create_empty_question_set(
    body: QuestionSetNameBody, caller: AdminDep, services: ServicesDep
) -> QuestionSetResponse:
    """A set to write questions into."""
    return QuestionSetResponse(**_question_set(services.question_sets.create_empty(caller, body.name)))


@router.post("/question-sets/generate", response_model=QuestionSetResponse, status_code=status.HTTP_202_ACCEPTED)
def generate_question_set(body: GenerateQuestionsBody, caller: AdminDep, services: ServicesDep) -> QuestionSetResponse:
    """Writes questions from the agent's documents in the background: two model calls a question, at most three."""
    wanted = GenerationInput(
        name=body.name,
        app_id=AppId(body.app_id),
        knowledge_base_ids=tuple(KnowledgeBaseId(i) for i in body.knowledge_base_ids),
        questions=body.questions,
        kinds=tuple(body.kinds),
        model=body.model.choice(),
        document_ids=None if body.document_ids is None else tuple(DocumentId(i) for i in body.document_ids),
    )
    return QuestionSetResponse(**_question_set(services.question_generation.start(caller, wanted)))


@router.post("/question-sets/{set_id}/stop", response_model=QuestionSetResponse)
def stop_generating_questions(set_id: UUID, caller: AdminDep, services: ServicesDep) -> QuestionSetResponse:
    """The questions so far stay, to be reviewed."""
    return QuestionSetResponse(**_question_set(services.question_generation.stop(caller, QuestionSetId(set_id))))


@router.post("/question-sets/{set_id}/accept", response_model=QuestionSetResponse)
def accept_question_set(set_id: UUID, caller: AdminDep, services: ServicesDep) -> QuestionSetResponse:
    """The generated questions were reviewed: evaluations may use them."""
    return QuestionSetResponse(**_question_set(services.question_generation.accept(caller, QuestionSetId(set_id))))


@router.get("/question-sets/{set_id}", response_model=QuestionSetDetailResponse)
def get_question_set(set_id: UUID, caller: AdminDep, services: ServicesDep) -> QuestionSetDetailResponse:
    found, questions = services.question_sets.get(caller, QuestionSetId(set_id))
    return QuestionSetDetailResponse(**_question_set(found), items=[QuestionResponse.of(q) for q in questions])


@router.patch("/question-sets/{set_id}", response_model=QuestionSetResponse)
def rename_question_set(
    set_id: UUID, body: QuestionSetNameBody, caller: AdminDep, services: ServicesDep
) -> QuestionSetResponse:
    renamed = services.question_sets.rename(caller, QuestionSetId(set_id), body.name)
    return QuestionSetResponse(**_question_set(renamed))


@router.post("/question-sets/{set_id}/questions", response_model=QuestionResponse, status_code=status.HTTP_201_CREATED)
def add_question(set_id: UUID, body: QuestionBody, caller: AdminDep, services: ServicesDep) -> QuestionResponse:
    """At the end of the set."""
    added = services.question_sets.add_question(caller, QuestionSetId(set_id), body.question_text())
    return QuestionResponse.of(added)


@router.patch("/question-sets/{set_id}/questions/{question_id}", response_model=QuestionResponse)
def replace_question(
    set_id: UUID, question_id: UUID, body: QuestionBody, caller: AdminDep, services: ServicesDep
) -> QuestionResponse:
    """Replaces every text; without `expected_answer` or `criterion` the question has none."""
    replaced = services.question_sets.replace_question(
        caller, QuestionSetId(set_id), QuestionId(question_id), body.question_text()
    )
    return QuestionResponse.of(replaced)


@router.delete("/question-sets/{set_id}/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_question(set_id: UUID, question_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.question_sets.remove_question(caller, QuestionSetId(set_id), QuestionId(question_id))


@router.delete("/question-sets/{set_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question_set(set_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Evaluations that used it keep their own copy of the questions."""
    services.question_sets.delete(caller, QuestionSetId(set_id))


@router.get("/runs", response_model=list[EvaluationResponse])
def list_evaluations(caller: AdminDep, services: ServicesDep) -> list[EvaluationResponse]:
    return [EvaluationResponse(**_evaluation(e)) for e in services.evaluation_runs.all(caller)]


@router.post("/runs", response_model=EvaluationResponse, status_code=status.HTTP_201_CREATED)
def start_evaluation(body: StartEvaluationBody, caller: AdminDep, services: ServicesDep) -> EvaluationResponse:
    """Asks the agent every question once per variant, and has the judge score each answer."""
    wanted = EvaluationInput(
        question_set_id=QuestionSetId(body.question_set_id),
        app_id=AppId(body.app_id),
        variants=tuple(VariantInput(v.prompt, v.model.choice() if v.model else None) for v in body.variants),
        metrics=tuple(body.metrics),
        judge=body.judge.choice() if body.judge else None,
        embedding=body.embedding.choice() if body.embedding else None,
        use_tools=body.use_tools,
        criteria=tuple(body.criteria),
    )
    return EvaluationResponse(**_evaluation(services.evaluation_runs.start(caller, wanted)))


@router.get("/runs/{evaluation_id}", response_model=EvaluationDetailResponse)
def get_evaluation(evaluation_id: UUID, caller: AdminDep, services: ServicesDep) -> EvaluationDetailResponse:
    return _detail(*services.evaluation_runs.get(caller, EvaluationId(evaluation_id)))


@router.get("/runs/{evaluation_id}/rows", response_model=list[EvaluationRowResponse])
def list_evaluation_rows(
    evaluation_id: UUID,
    caller: AdminDep,
    services: ServicesDep,
    query: Annotated[EvaluationRowsQuery, Query()],
) -> list[EvaluationRowResponse]:
    """Questions `offset + 1` to `offset + limit`, each with the answer of every variant."""
    page = Page(query.offset, query.limit, query.failed_criteria)
    answers = services.evaluation_runs.answers(caller, EvaluationId(evaluation_id), page)
    rows: dict[int, EvaluationRowResponse] = {}
    for item in answers:
        row = rows.setdefault(
            item.position,
            EvaluationRowResponse(
                position=item.position,
                question=item.question,
                expected_answer=item.expected_answer,
                criterion=item.criterion,
                answers=[],
            ),
        )
        row.answers.append(_answer(item))
    return list(rows.values())


@router.post("/runs/{evaluation_id}/cancel", response_model=EvaluationResponse)
def cancel_evaluation(evaluation_id: UUID, caller: AdminDep, services: ServicesDep) -> EvaluationResponse:
    """Answers being made are finished; no new ones start."""
    return EvaluationResponse(**_evaluation(services.evaluation_runs.cancel(caller, EvaluationId(evaluation_id))))


@router.post("/runs/{evaluation_id}/resume", response_model=EvaluationResponse)
def resume_evaluation(evaluation_id: UUID, caller: AdminDep, services: ServicesDep) -> EvaluationResponse:
    """Answer what is missing or failed in an evaluation that ended; finished answers are kept."""
    return EvaluationResponse(**_evaluation(services.evaluation_runs.resume(caller, EvaluationId(evaluation_id))))


@router.delete("/runs/{evaluation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_evaluation(evaluation_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.evaluation_runs.delete(caller, EvaluationId(evaluation_id))


@router.get("/runs/{evaluation_id}/result", response_class=Response)
def download_evaluation_result(evaluation_id: UUID, caller: AdminDep, services: ServicesDep) -> Response:
    return _workbook(services.evaluation_runs.export(caller, EvaluationId(evaluation_id)), "evaluation.xlsx")


def _workbook(content: bytes, filename: str) -> Response:
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _question_set(record: QuestionSet) -> dict[str, Any]:
    generation = record.generation
    return {
        "id": record.id,
        "name": record.name,
        "questions": record.questions,
        "with_expected_answer": record.with_expected_answer,
        "with_criterion": record.with_criterion,
        "created_at": record.created_at,
        "status": record.status,
        "generation": generation
        and GenerationResponse(
            wanted=generation.wanted,
            made=generation.made,
            skipped=generation.skipped,
            requests=generation.usage.requests,
            input_tokens=generation.usage.input_tokens,
            output_tokens=generation.usage.output_tokens,
            error_code=generation.error_code,
        ),
    }


def _evaluation(record: Evaluation) -> dict[str, Any]:
    return {
        "id": record.id,
        "question_set_name": record.question_set_name,
        "app_id": record.app_id,
        "app_name": record.app_name,
        "models": [v.model.model for v in record.variants],
        "metrics": list(record.metrics),
        "status": record.status,
        "error_code": record.error_code,
        "answers": record.counts.total,
        "done": record.counts.done,
        "failed": record.counts.failed,
        "created_at": record.created_at,
        "finished_at": record.finished_at,
    }


def _detail(record: Evaluation, summary: EvaluationSummary) -> EvaluationDetailResponse:
    return EvaluationDetailResponse(
        **_evaluation(record),
        criteria=list(record.criteria),
        variants=[
            VariantSummaryResponse(
                prompt=variant.prompt,
                model=EvaluationModelBody(provider=variant.model.provider, model=variant.model.model),
                means=[MetricMeanResponse(metric=m.metric, mean=m.mean, scored=m.scored) for m in found.means],
                verdicts=[
                    VerdictCountResponse(criterion=v.criterion, passed=v.passed, judged=v.judged)
                    for v in found.verdicts
                ],
                answered=found.answered,
                failed=found.failed,
                input_tokens=found.input_tokens,
                output_tokens=found.output_tokens,
                mean_latency_ms=found.mean_latency_ms,
            )
            for variant, found in zip(record.variants, summary.variants, strict=True)
        ],
        comparison=[
            MetricComparisonResponse(
                metric=c.metric,
                compared=c.compared,
                difference=c.difference,
                better=c.better,
                worse=c.worse,
                same=c.same,
            )
            for c in summary.comparison
        ],
        criteria_comparison=[
            VerdictComparisonResponse(
                criterion=c.criterion, compared=c.compared, better=c.better, worse=c.worse, same=c.same
            )
            for c in summary.criteria_comparison
        ],
        failed_criteria=summary.failed_criteria,
        judge=EvaluationModelBody.of(record.judge),
        embedding=EvaluationModelBody.of(record.embedding),
        use_tools=record.use_tools,
        judge_requests=record.judge_usage.requests,
        judge_input_tokens=record.judge_usage.input_tokens,
        judge_output_tokens=record.judge_usage.output_tokens,
    )


def _answer(item: StoredAnswer) -> EvaluationAnswerResponse:
    result = item.result
    return EvaluationAnswerResponse(
        status=item.status,
        answer=result.answer,
        contexts=list(result.contexts),
        tools=list(result.tools),
        scores=dict(result.scores or {}),
        problems=[MetricProblemResponse(metric=p.metric, problem=p.problem) for p in result.problems],
        verdicts=[
            VerdictResponse(criterion=v.criterion, passed=v.passed, reason=v.reason, problem=v.problem)
            for v in result.verdicts
        ],
        error_code=result.error_code,
        latency_ms=result.latency_ms,
    )
