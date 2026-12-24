import { expect, it } from "vitest";

import type { MetricResponse, QuestionSetResponse } from "@/shared/api";

import {
  costOf,
  EMPTY_DRAFT,
  type EvaluationDraft,
  requestOf,
  usableMetrics,
} from "./evaluation-draft";

const FAITHFULNESS: MetricResponse = {
  name: "faithfulness",
  group: "answer",
  needs_judge: true,
  needs_embedding: false,
  needs_contexts: true,
  needs_expected_answer: false,
  judge_calls: 2,
};
const CORRECTNESS: MetricResponse = {
  ...FAITHFULNESS,
  name: "answer_correctness",
  needs_embedding: true,
  needs_expected_answer: true,
  judge_calls: 3,
};
const METRICS = [FAITHFULNESS, CORRECTNESS];
const SET: QuestionSetResponse = {
  id: "set",
  name: "Refunds",
  questions: 10,
  with_expected_answer: 4,
  with_criterion: 0,
  status: "ready",
  generation: null,
  created_at: "2027-01-06T00:00:00Z",
};
const JUDGE = { provider: "openai", model: "strong" };
const READY: EvaluationDraft = {
  ...EMPTY_DRAFT,
  appId: "app",
  setId: "set",
  metrics: ["faithfulness", "answer_correctness"],
  judge: JUDGE,
  embedding: { provider: "openai", model: "embed" },
};

it("counts answers per variant, and judge calls only where a metric can score", () => {
  const draft = { ...READY, variants: [{}, { model: JUDGE }] };
  expect(costOf(draft, METRICS, SET)).toEqual({ answers: 20, judgeCalls: (10 * 2 + 4 * 3) * 2 });
});

it("drops the metrics that need an expected answer when the set has none", () => {
  const usable = usableMetrics(READY, METRICS, { ...SET, with_expected_answer: 0 });
  expect(usable).toEqual([FAITHFULNESS]);
});

it("names the first thing that is missing", () => {
  const gap = (change: Partial<EvaluationDraft>, metrics = METRICS) =>
    requestOf({ ...READY, ...change }, metrics, SET);
  expect(gap({ appId: null })).toEqual({ gap: "agent" });
  expect(gap({ setId: null })).toEqual({ gap: "questions" });
  expect(gap({ variants: [{ prompt: " " }] })).toEqual({ gap: "prompt" });
  expect(gap({ variants: [{ prompt: null }, {}] })).toEqual({ gap: "sameVariants" });
  expect(gap({}, [])).toEqual({ gap: "metrics" });
  expect(gap({ judge: null })).toEqual({ gap: "judge" });
  expect(gap({ embedding: null })).toEqual({ gap: "embedding" });
});

it("sends only the models the chosen metrics use", () => {
  expect(requestOf(READY, [FAITHFULNESS], SET)).toEqual({
    body: {
      question_set_id: "set",
      app_id: "app",
      variants: [{}],
      metrics: ["faithfulness"],
      criteria: [],
      judge: JUDGE,
      embedding: null,
      use_tools: true,
    },
  });
});

it("counts one judge call per criterion and answer", () => {
  const draft = { ...READY, variants: [{}, { model: JUDGE }], criteria: ["Polite.", " "] };
  const set = { ...SET, with_criterion: 3 };
  expect(costOf(draft, [], set)).toEqual({ answers: 20, judgeCalls: (10 + 3) * 2 });
});

it("needs no score with a criterion, but a judge", () => {
  const draft = { ...READY, metrics: [], criteria: ["  Is   polite. ", ""] };
  expect(requestOf(draft, [], SET)).toMatchObject({
    body: { metrics: [], criteria: ["Is polite."], judge: JUDGE, embedding: null },
  });
  expect(requestOf({ ...draft, judge: null }, [], SET)).toEqual({ gap: "judge" });
  expect(requestOf({ ...draft, criteria: ["Polite.", "polite. "] }, [], SET)).toEqual({
    gap: "sameCriteria",
  });
  // Criteria of the questions count too.
  const own = requestOf({ ...draft, criteria: [] }, [], { ...SET, with_criterion: 1 });
  expect(own).toMatchObject({ body: { metrics: [], criteria: [] } });
});
