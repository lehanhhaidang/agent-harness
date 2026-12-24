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
import { QuestionSetPage } from "./question-set-page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }));

const id = (at: number) => `01a2a110-daf8-72d8-a60c-${String(at).padStart(12, "0")}`;
const SET = {
  id: id(1),
  name: "Basics",
  questions: 1,
  with_expected_answer: 1,
  created_at: "2026-12-24T10:00:00Z",
};
const QUESTION = { id: id(2), question: "Opening hours?", expected_answer: "9 to 17" };

type Sent = { method: string; path: string; body: unknown };
let sent: Sent[] = [];
let sets = [SET];
let refuse = 0;

beforeEach(() => {
  sent = [];
  sets = [SET];
  refuse = 0;
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (async (request: Request) => {
      const path = new URL(request.url).pathname.replace(
        "/console/api/evaluation/question-sets",
        "",
      );
      if (request.method === "GET") {
        return Response.json(path ? { ...SET, items: [QUESTION] } : sets);
      }
      if (request.method === "DELETE") {
        sent.push({ method: "DELETE", path, body: null });
        return new Response(null, { status: 204 });
      }
      const body: unknown = await request.json();
      sent.push({ method: request.method, path, body });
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
      body: { question: "When do you open?", expected_answer: null },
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
        body: { question: "Are you open on Sunday?", expected_answer: "Closed." },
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
