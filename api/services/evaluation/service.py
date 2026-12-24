"""Score rows on canonical metrics with the workspace's chosen judge and embedding models (spec P7-01).

The service checks the request before any provider call, then hands the rows to the `Scorer` port with
a judge built from the workspace's credentials and an embedder bound to the workspace's embedding model.

Invariants:
- No provider is called for a request that names an unknown metric, lacks a needed model, or names a
  provider the workspace has not configured.
- Judge and embedding calls use only the workspace's own credentials.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from enums.evaluation import MetricName
from enums.providers import EmbeddingAvailability, ManagedModelKind, ProviderErrorKind
from libs.caller import WorkspaceId
from services.embeddings.contracts import EmbeddingError, EmbeddingUnavailableError
from services.embeddings.service import EmbeddingService
from services.evaluation.contracts import (
    METRICS,
    EvaluationRow,
    InvalidEvaluationRequestError,
    JudgeCredentials,
    JudgeModel,
    MetricInfo,
    ModelChoice,
    Scorer,
    ScoringCallError,
    ScoringRequest,
    ScoringResult,
    Vector,
)
from services.managed_models.contracts import ManagedModelNames, require_lent

RETRYABLE_KINDS = frozenset({ProviderErrorKind.RATE_LIMIT, ProviderErrorKind.UNAVAILABLE})


@dataclass(frozen=True, slots=True)
class EvaluationService:
    scorer: Scorer
    credentials: JudgeCredentials
    embeddings: EmbeddingService
    managed: ManagedModelNames | None = None

    def metrics(self) -> list[MetricInfo]:
        """Every supported metric with its group and needs, in display order."""
        return list(METRICS.values())

    def check(
        self, workspace_id: WorkspaceId, wanted: ScoringRequest
    ) -> "tuple[list[MetricName], JudgeModel | None, WorkspaceEmbedder | None]":
        """The metrics and the models they need; there may be no metric when there are criteria.

        Raises `InvalidEvaluationRequestError`; calls no provider."""
        with_criteria = bool(wanted.criteria) or wanted.own_criteria
        names = _metric_names(wanted.metrics, may_be_empty=with_criteria)
        infos = [METRICS[name] for name in names]
        judged = with_criteria or any(i.needs_judge for i in infos)
        judge_model = self.model(workspace_id, wanted.judge) if judged else None
        embedder = None
        if any(i.needs_embedding for i in infos):
            embedder = self._embedder(workspace_id, wanted.embedding, [i for i in infos if i.needs_embedding])
        return names, judge_model, embedder

    def score(self, workspace_id: WorkspaceId, rows: Sequence[EvaluationRow], wanted: ScoringRequest) -> ScoringResult:
        """Raises `InvalidEvaluationRequestError` before any provider call; per-metric failures are on the rows."""
        names, judge_model, embedder = self.check(workspace_id, wanted)
        if not rows:
            return ScoringResult(rows=[])
        return self.scorer.score(rows, names, judge_model, embedder, wanted.criteria)

    def model(self, workspace_id: WorkspaceId, choice: ModelChoice | None) -> JudgeModel:
        """The chosen chat model with its credentials.

        Raises `InvalidEvaluationRequestError`, or `ModelNotAvailableError` for a model that is not lent."""
        if choice is None:
            raise InvalidEvaluationRequestError(
                "judge_not_configured", "Choose a judge model for these scores and criteria."
            )
        require_lent(self.managed, workspace_id, ManagedModelKind.CHAT, (choice.provider, choice.model.strip()))
        credentials = self.credentials.get(workspace_id, choice.provider)
        if credentials is None or not choice.model.strip():
            raise InvalidEvaluationRequestError(
                "judge_not_configured", f"Configure the {choice.provider} provider and choose a judge model first."
            )
        return JudgeModel(provider=choice.provider, model=choice.model.strip(), credentials=dict(credentials))

    def _embedder(
        self, workspace_id: WorkspaceId, choice: ModelChoice | None, needing: list[MetricInfo]
    ) -> "WorkspaceEmbedder":
        if choice is None or not choice.model.strip():
            names = ", ".join(i.name for i in needing)
            raise InvalidEvaluationRequestError("embedding_required", f"Choose an embedding model for: {names}.")
        if (
            self.embeddings.availability(workspace_id, choice.provider, choice.model.strip())
            is not EmbeddingAvailability.READY
        ):
            raise InvalidEvaluationRequestError(
                "embedding_not_ready", f"{choice.provider} cannot embed for this workspace. Configure it first."
            )
        return WorkspaceEmbedder(self.embeddings, workspace_id, choice.provider, choice.model.strip())


@dataclass(frozen=True, slots=True)
class WorkspaceEmbedder:
    """`TextEmbedder` bound to one workspace and embedding model.

    Uses query embeddings, so evaluation texts never enter the knowledge document cache; usage is
    recorded by the embeddings slice.
    """

    embeddings: EmbeddingService
    workspace_id: WorkspaceId
    provider: str
    model: str

    def embed(self, text: str) -> Vector:
        try:
            return self.embeddings.embed_query(self.workspace_id, self.provider, self.model, text).vectors[0]
        except EmbeddingUnavailableError as error:
            raise ScoringCallError("embedding", ProviderErrorKind.INVALID_REQUEST, retryable=False) from error
        except EmbeddingError as error:
            raise ScoringCallError("embedding", error.kind, retryable=error.kind in RETRYABLE_KINDS) from error


def _metric_names(requested: Sequence[str], *, may_be_empty: bool) -> list[MetricName]:
    if not requested and not may_be_empty:
        raise InvalidEvaluationRequestError("no_metrics", "Choose at least one metric or write a criterion.")
    known = {name.value: name for name in MetricName}
    unknown = [name for name in requested if name not in known]
    if unknown:
        raise InvalidEvaluationRequestError("unknown_metric", f"Unknown metric: {', '.join(unknown)}.")
    return list(dict.fromkeys(known[name] for name in requested))
