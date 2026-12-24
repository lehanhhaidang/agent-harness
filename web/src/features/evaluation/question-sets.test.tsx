// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { client as api } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { AddToQuestionSet } from "./add-to-question-set";
import { GenerateQuestionsDialog } from "./generate-questions-dialog";
import { QuestionSetPage } from "./question-set-page";

const push = vi.fn<(href: string) => void>();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const id = (at: number) => `01a2a110-daf8-72d8-a60c-${String(at).padStart(12, "0")}`;
const SET = {
  id: id(1),
  name: "Basics",
  questions: 1,
  with_expected_answer: 1,
  with_criterion: 0,
  created_at: "2026-12-24T10:00:00Z",
  status: "ready",
  generation: null as object | null,
};
const QUESTION = {
  id: id(2),
  question: "Opening hours?",
  expected_answer: "9 to 17",
  criterion: "Names the days.",
  source: null,
};

const BASE = {
  document_count: 2,
  embedding_dimension: null,
  property_fields: [],
  search_mode: "full_text",
  created_at: SET.created_at,
};
const DOCUMENT = {
  knowledge_base_id: id(5),
  extension: "pdf",
  size_bytes: 1,
  status: "ready",
  error: null,
  enabled: true,
  char_count: 1,
  segment_count: 1,
  warnings: [],
  properties: {},
  created_at: SET.created_at,
};
const PROGRESS = {
  wanted: 20,
  made: 7,
  skipped: 2,
  requests: 18,
  input_tokens: 900,
  output_tokens: 100,
  error_code: null as string | null,
};
const AGENT = {
  model: { provider: null, model: null },
  memory_tokens: 1,
  show_tool_activity: true,
  summarize_history: true,
};
/** What the generate dialog reads besides question sets. */
const OTHER: Record<string, object> = {
  "/apps": [{ id: id(4), name: "Help desk", created_at: SET.created_at, ...AGENT }],
  [`/apps/${id(4)}/knowledge`]: { knowledge_base_ids: [id(5), id(6)] },
  "/knowledge-bases": [
    { ...BASE, id: id(5), name: "Handbook" },
    {
      ...BASE,
      id: id(6),
      name: "Elsewhere",
      external: { api_id: id(8), knowledge_id: "k" },
    },
    { ...BASE, id: id(7), name: "Not linked" },
  ],
  [`/knowledge-bases/${id(5)}/documents`]: [
    { ...DOCUMENT, id: id(10), name: "Leave.pdf" },
    { ...DOCUMENT, id: id(11), name: "Queued.pdf", status: "queued" },
  ],
  "/providers": [],
};

type Sent = { method: string; path: string; body: unknown };
let sent: Sent[] = [];
let sets = [SET];
let refuse = 0;
let detail: object = {};

beforeEach(() => {
  sent = [];
  sets = [SET];
  refuse = 0;
  detail = { ...SET, items: [QUESTION] };
  push.mockReset();
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (async (request: Request) => {
      const path = new URL(request.url).pathname.replace(
        "/console/api/evaluation/question-sets",
        "",
      );
      const other = OTHER[path.replace("/console/api", "")];
      if (other) return Response.json(other);
      if (request.method === "GET") {
        return Response.json(path ? detail : sets);
      }
      if (request.method === "DELETE") {
        sent.push({ method: "DELETE", path, body: null });
        return new Response(null, { status: 204 });
      }
      const text = await request.text();
      const body: unknown = text ? JSON.parse(text) : null;
      sent.push({ method: request.method, path, body });
      if (path === "/generate") return Response.json({ ...SET, id: id(9) }, { status: 202 });
      if (/\/(stop|accept)$/.test(path)) return Response.json(SET);
      if (path === "/empty") return Response.json({ ...SET, id: id(9) }, { status: 201 });
      if (refuse-- > 0) {
        return Response.json({ code: "question_set_full", message: "x" }, { status: 422 });
      }
      return Response.json(QUESTION, { status: 201 });
    }) as typeof fetch,
  });
});
afterEach(cleanup);

function show(node: ReactNode) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>{node}</ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

const write = (label: RegExp | string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) =>
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name }));

async function choose(field: RegExp, option: string) {
  fireEvent.click(screen.getByRole("combobox", { name: field }));
  const item = await screen.findByRole("option", { name: option });
  // Base UI selects on click only after the press started on the item.
  fireEvent.pointerDown(item, { pointerType: "mouse" });
  fireEvent.mouseUp(item);
  fireEvent.click(item);
}

it("edits a question, and an emptied expected answer is removed", async () => {
  show(<QuestionSetPage setId={SET.id} />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  write("Question", "When do you open?");
  write(/^Expected answer/, "");
  press("Save");

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(sent).toEqual([
    {
      method: "PATCH",
      path: `/${SET.id}/questions/${QUESTION.id}`,
      body: { question: "When do you open?", expected_answer: null, criterion: "Names the days." },
    },
  ]);
});

it("adds a question, and removes one only after asking", async () => {
  show(<QuestionSetPage setId={SET.id} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add question" }));
  write("Question", "Where are you?");
  press("Add question");
  await waitFor(() => expect(sent).toHaveLength(1));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  expect(sent).toHaveLength(1);
  press("Remove");
  await waitFor(() => expect(sent[1]?.method).toBe("DELETE"));
});

it("keeps a real question with the agent's answer to correct", async () => {
  show(<AddToQuestionSet question="And on Sunday?" answer="Closed." followsUp />);
  fireEvent.click(screen.getByRole("button", { name: "Add to question set" }));
  expect(screen.getByText(/came after others/)).toBeTruthy();
  expect(screen.getByText(/Correct it if it is wrong/)).toBeTruthy();
  write("Question", "Are you open on Sunday?");
  await waitFor(() =>
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(false),
  );
  press("Save");

  await waitFor(() =>
    expect(sent).toEqual([
      {
        method: "POST",
        path: `/${SET.id}/questions`,
        body: { question: "Are you open on Sunday?", expected_answer: "Closed.", criterion: null },
      },
    ]),
  );
});

it("creates a new set once, even when the question is refused at first", async () => {
  sets = [];
  refuse = 1;
  show(<AddToQuestionSet question="Hours?" answer="" followsUp={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Add to question set" }));
  fireEvent.change(await screen.findByLabelText("Name of the new set"), {
    target: { value: "Real ones" },
  });
  press("Save");
  expect(await screen.findByRole("alert")).toBeTruthy();
  press("Save");

  expect(await screen.findByText("Added to the question set.")).toBeTruthy();
  expect(sent.map((request) => request.path)).toEqual([
    "/empty",
    `/${id(9)}/questions`,
    `/${id(9)}/questions`,
  ]);
});

it("cannot be changed while questions are generated, and can be stopped", async () => {
  detail = { ...SET, status: "generating", generation: PROGRESS, items: [QUESTION] };
  show(<QuestionSetPage setId={SET.id} />);

  expect(await screen.findByText("7 of 20 questions")).toBeTruthy();
  expect(
    screen.getByText("18 model calls, 1,000 tokens, tries without a question: 2"),
  ).toBeTruthy();
  for (const name of ["Add question", "Edit", "Remove", "Use this set"]) {
    expect(screen.queryByRole("button", { name })).toBeNull();
  }
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(sent[0]?.path).toBe(`/${SET.id}/stop`));
});

it("shows where a question comes from and why it ended, then accepts the set", async () => {
  const source = { kind: "two_part", document_name: "Leave.pdf", passage: "Staff get 12 days." };
  detail = {
    ...SET,
    status: "review",
    generation: { ...PROGRESS, error_code: "quota" },
    items: [{ ...QUESTION, source }],
  };
  show(<QuestionSetPage setId={SET.id} />);

  expect(await screen.findByText("Two things at once · Leave.pdf")).toBeTruthy();
  expect(screen.getByText("Staff get 12 days.")).toBeTruthy();
  expect(screen.getByText("The model provider's quota is used up.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Use this set" }));
  await waitFor(() => expect(sent[0]?.path).toBe(`/${SET.id}/accept`));
});

it("offers the agent's own knowledge and only starts when everything is chosen", async () => {
  show(<GenerateQuestionsDialog />);
  fireEvent.click(screen.getByRole("button", { name: "Generate from documents" }));
  const start = () => screen.getByRole<HTMLButtonElement>("button", { name: "Generate" });
  expect(start().disabled).toBe(true);
  await choose(/Agent/, "Help desk");

  expect(await screen.findByRole("checkbox", { name: "Handbook" })).toBeTruthy();
  expect(screen.queryByRole("checkbox", { name: "Elsewhere" })).toBeNull();
  expect(screen.queryByRole("checkbox", { name: "Not linked" })).toBeNull();
  await choose(/Documents/, "Only some documents");
  expect(await screen.findByRole("checkbox", { name: "Leave.pdf" })).toBeTruthy();
  expect(screen.queryByRole("checkbox", { name: "Queued.pdf" })).toBeNull();
  expect(start().disabled).toBe(true);
});
