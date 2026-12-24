import type {
  EvaluationModelBody,
  MetricName,
  MetricResponse,
  QuestionSetResponse,
  StartEvaluationBody,
  VariantBody,
} from "@/shared/api";

/** What the admin has filled in so far. */
export type EvaluationDraft = {
  appId: string | null;
  setId: string | null;
  variants: VariantBody[];
  metrics: MetricName[];
  /** As typed: blank ones are left out when the evaluation starts. */
  criteria: string[];
  judge: EvaluationModelBody | null;
  embedding: EvaluationModelBody | null;
  useTools: boolean;
};

export const EMPTY_DRAFT: EvaluationDraft = {
  appId: null,
  setId: null,
  variants: [{}],
  metrics: [],
  criteria: [],
  judge: null,
  embedding: null,
  useTools: true,
};

/** The chosen metrics that can score `set`: a set without expected answers rules some out. */
export function usableMetrics(
  draft: EvaluationDraft,
  metrics: readonly MetricResponse[],
  set: QuestionSetResponse | undefined,
): MetricResponse[] {
  return metrics.filter(
    (metric) =>
      draft.metrics.includes(metric.name) &&
      (!metric.needs_expected_answer || (set?.with_expected_answer ?? 0) > 0),
  );
}

/** The API's limits. */
export const MAX_CRITERIA = 5;
export const MAX_CRITERION = 500;

export function writtenCriteria(draft: EvaluationDraft): string[] {
  return draft.criteria.map((text) => text.trim().replace(/\s+/g, " ")).filter(Boolean);
}

/** Whether a chosen score, a criterion, or a question's own criterion needs the judge. */
export function needsJudge(
  draft: EvaluationDraft,
  metrics: readonly MetricResponse[],
  set: QuestionSetResponse | undefined,
): boolean {
  return (
    metrics.some((metric) => metric.needs_judge) ||
    writtenCriteria(draft).length > 0 ||
    (set?.with_criterion ?? 0) > 0
  );
}

export type EvaluationCost = { answers: number; judgeCalls: number };

/** How many answers and, roughly, how many judge calls the evaluation takes. */
export function costOf(
  draft: EvaluationDraft,
  metrics: readonly MetricResponse[],
  set: QuestionSetResponse,
): EvaluationCost {
  const calls = (metric: MetricResponse) =>
    metric.judge_calls * (metric.needs_expected_answer ? set.with_expected_answer : set.questions);
  const criteria = writtenCriteria(draft).length * set.questions + set.with_criterion;
  const perVariant = metrics.reduce((sum, metric) => sum + calls(metric), criteria);
  return {
    answers: set.questions * draft.variants.length,
    judgeCalls: perVariant * draft.variants.length,
  };
}

function sameVariants([first, second]: readonly VariantBody[]): boolean {
  return (
    first !== undefined &&
    second !== undefined &&
    (first.prompt ?? null) === (second.prompt ?? null) &&
    first.model?.provider === second.model?.provider &&
    first.model?.model === second.model?.model
  );
}

export type DraftGap =
  | "agent"
  | "questions"
  | "prompt"
  | "sameVariants"
  | "metrics"
  | "sameCriteria"
  | "judge"
  | "embedding";

/** The first thing still missing, or the request to send. */
export function requestOf(
  draft: EvaluationDraft,
  metrics: readonly MetricResponse[],
  set: QuestionSetResponse | undefined,
): { gap: DraftGap } | { body: StartEvaluationBody } {
  if (!draft.appId) return { gap: "agent" };
  if (!draft.setId) return { gap: "questions" };
  if (draft.variants.some((variant) => variant.prompt?.trim() === "")) return { gap: "prompt" };
  if (sameVariants(draft.variants)) return { gap: "sameVariants" };
  const criteria = writtenCriteria(draft);
  const judged = needsJudge(draft, metrics, set);
  if (metrics.length === 0 && !judged) return { gap: "metrics" };
  if (new Set(criteria.map((text) => text.toLowerCase())).size < criteria.length) {
    return { gap: "sameCriteria" };
  }
  const needsEmbedding = metrics.some((metric) => metric.needs_embedding);
  if (judged && !draft.judge) return { gap: "judge" };
  if (needsEmbedding && !draft.embedding) return { gap: "embedding" };
  return {
    body: {
      question_set_id: draft.setId,
      app_id: draft.appId,
      variants: draft.variants,
      metrics: metrics.map((metric) => metric.name),
      criteria,
      judge: judged ? draft.judge : null,
      embedding: needsEmbedding ? draft.embedding : null,
      use_tools: draft.useTools,
    },
  };
}
