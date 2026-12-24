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
  verdicts: [
    { criterion: 0, passed: model === "large" ? 2 : 1, judged: 2 },
    { criterion: null, passed: 0, judged: 0 },
  ],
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
  criteria: ["Is polite."],
  criteria_comparison: [
    { criterion: 0, compared: 2, better: 1, worse: 0, same: 1 },
    { criterion: null, compared: 0, better: 0, worse: 0, same: 0 },
  ],
  failed_criteria: 1,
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
  verdicts: [],
  status: "done",
  tools: [],
  ...change,
});

const ROWS: EvaluationRowResponse[] = [
  {
    position: 1,
    question: "How long do refunds take?",
    expected_answer: "30 days",
    criterion: "Names the number of days.",
    answers: [
      answer({
        scores: {},
        problems: [{ metric: "faithfulness", problem: "missing_contexts" }],
        verdicts: [
          { criterion: 0, passed: false, reason: "It is curt.", problem: null },
          { criterion: null, passed: null, reason: "", problem: "judge_failed" },
        ],
      }),
      answer({ answer: "", scores: {}, status: "failed", error_code: "rate_limited" }),
    ],
  },
];

const state = vi.hoisted(() => ({
  detail: {} as unknown,
  sent: [] as string[],
  asked: {} as object,
}));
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
    useEvaluationRows: (_: string, asked: object) => {
      state.asked = asked;
      return { isError: false, data: ROWS };
    },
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
  const row = within(screen.getAllByRole("table")[0]!).getByRole("row", { name: /Faithfulness/ });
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

it("says how many answers met each criterion, and why one did not", () => {
  show();
  const row = screen.getByRole("row", { name: /Is polite/ });
  expect(row.textContent).toContain("1 of 2 passed");
  expect(row.textContent).toContain("2 of 2 passed");
  expect(row.textContent).toContain("1 only B passed, 0 only A passed, 1 same");

  // What could not be judged is not a fail and does not count.
  expect(document.body.textContent).toContain("0 of 1 criteria met");
  const verdicts = screen
    .getAllByRole("listitem", { hidden: true })
    .map((item) => item.textContent);
  expect(verdicts).toContain("FailIs polite.It is curt.");
  expect(verdicts).toContain("Not judgedNames the number of days.the judge failed");
});

it("shows only the questions that failed a criterion", () => {
  show();
  fireEvent.click(screen.getByRole("switch", { name: /failed a criterion \(1\)/ }));
  expect(state.asked).toEqual({ page: 0, failedCriteria: true, active: false });
});
