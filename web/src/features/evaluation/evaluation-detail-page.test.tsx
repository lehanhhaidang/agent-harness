// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type {
  EvaluationAnswerResponse,
  EvaluationDetailResponse,
  EvaluationRowResponse,
} from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { TooltipProvider } from "@/shared/ui";

import { EvaluationDetailPage } from "./evaluation-detail-page";

const variant = (model: string, mean: number) => ({
  prompt: `Prompt of ${model}`,
  model: { provider: "openai", model },
  means: [{ metric: "faithfulness" as const, mean, scored: 2 }],
  answered: 2,
  failed: 0,
  input_tokens: 100,
  output_tokens: 20,
  mean_latency_ms: 1500,
});

const DETAIL: EvaluationDetailResponse = {
  id: "ev",
  app_id: "app",
  app_name: "Support",
  question_set_name: "Refunds",
  status: "completed",
  error_code: null,
  metrics: ["faithfulness"],
  models: ["small", "large"],
  answers: 4,
  done: 4,
  failed: 0,
  created_at: "2027-01-06T00:00:00Z",
  finished_at: "2027-01-06T00:05:00Z",
  use_tools: true,
  judge: { provider: "openai", model: "strong" },
  embedding: null,
  judge_requests: 8,
  judge_input_tokens: 1000,
  judge_output_tokens: 234,
  variants: [variant("small", 0.5), variant("large", 0.75)],
  comparison: [
    { metric: "faithfulness", compared: 2, difference: 0.25, better: 1, worse: 0, same: 1 },
  ],
};

const answer = (change: Partial<EvaluationAnswerResponse>): EvaluationAnswerResponse => ({
  answer: "Within 30 days.",
  contexts: [],
  error_code: null,
  latency_ms: 1000,
  problems: [],
  scores: { faithfulness: 1 },
  status: "done",
  tools: [],
  ...change,
});

const ROWS: EvaluationRowResponse[] = [
  {
    position: 1,
    question: "How long do refunds take?",
    expected_answer: "30 days",
    answers: [
      answer({ scores: {}, problems: [{ metric: "faithfulness", problem: "missing_contexts" }] }),
      answer({ answer: "", scores: {}, status: "failed", error_code: "rate_limited" }),
    ],
  },
];

const state = vi.hoisted(() => ({ detail: {} as unknown, sent: [] as string[] }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => undefined }) }));
vi.mock("./evaluation-queries", () => {
  const action = (name: string) => () => ({
    mutate: () => state.sent.push(name),
    isPending: false,
    error: null,
  });
  return {
    ROWS_PER_PAGE: 20,
    isActive: (status: string) => status === "pending" || status === "running",
    useEvaluation: () => ({ isError: false, data: state.detail }),
    useEvaluationRows: () => ({ isError: false, data: ROWS }),
    useCancelEvaluation: action("cancel"),
    useResumeEvaluation: action("resume"),
    useDeleteEvaluation: action("delete"),
  };
});

function show(change: Partial<EvaluationDetailResponse> = {}) {
  state.detail = { ...DETAIL, ...change };
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <TooltipProvider>
        <EvaluationDetailPage evaluationId="ev" />
      </TooltipProvider>
    </I18nextProvider>,
  );
}

beforeEach(() => {
  state.sent = [];
});
afterEach(cleanup);

it("puts both variants side by side and says how the second did", () => {
  show();
  const row = within(screen.getByRole("table")).getByRole("row", { name: /Faithfulness/ });
  expect(row.textContent).toContain("0.50");
  expect(row.textContent).toContain("0.75");
  expect(row.textContent).toContain("+0.25");
  expect(row.textContent).toContain("1 better, 0 worse, 1 same");
});

it("explains a missing score and a missing answer", () => {
  show();
  expect(document.body.textContent).toContain("Faithfulness: the agent used no knowledge");
  expect(document.body.textContent).toContain("too many at once");
});

it("stops a running evaluation, and offers no delete until it ended", () => {
  show({ status: "running", done: 1 });
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  expect(state.sent).toEqual(["cancel"]);
});

it("continues an ended evaluation only when answers are missing", () => {
  show();
  expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  cleanup();

  show({ status: "failed", done: 3, failed: 1, error_code: "judge_not_configured" });
  expect(screen.getByRole("alert").textContent).toContain("credentials");
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(state.sent).toEqual(["resume"]);
});
