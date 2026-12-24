// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { WorkflowAnswerPage } from "./workflow-answer-page";

const { read, answer } = vi.hoisted(() => ({
  read: vi.fn<() => Promise<unknown>>(),
  answer: vi.fn<(options: { body: unknown }) => Promise<unknown>>(),
}));
vi.mock("@/shared/api", async (original) => ({
  ...(await original<object>()),
  getWorkflowQuestion: read,
  answerWorkflowQuestion: answer,
}));

const base = { title: "Post it?", text: "The text", submit_label: null, form: null, css: null };

afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  answer.mockResolvedValue({});
});

function show(question: object, approved?: boolean) {
  read.mockResolvedValue({ data: { ...base, ...question } });
  render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient()}>
        <I18nextProvider i18n={createI18n("en")}>
          <WorkflowAnswerPage token="tok" approved={approved} />
        </I18nextProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}

it("records the pressed button once, as the page opens", async () => {
  show({ answer_type: "approval" }, false);
  expect(await screen.findByText("Got it, thanks")).toBeDefined();
  expect(answer).toHaveBeenCalledTimes(1);
  expect(answer.mock.calls[0]?.[0].body).toEqual({ approved: false });
});

it("decides nothing without a button", async () => {
  show({ answer_type: "approval" });
  expect(await screen.findByText(/one of the buttons/)).toBeDefined();
  expect(answer).not.toHaveBeenCalled();
});

it("sends a text", async () => {
  show({ answer_type: "text", submit_label: "Go", css: ".answer-title{color:red}" });
  fireEvent.change(await screen.findByRole("textbox"), { target: { value: "Hi" } });
  expect(document.querySelector("style")?.textContent).toBe(".answer-title{color:red}");
  fireEvent.click(screen.getByRole("button", { name: "Go" }));
  expect(await screen.findByText("Got it, thanks")).toBeDefined();
  expect(answer.mock.calls[0]?.[0].body).toEqual({ values: { text: "Hi" } });
});

it("sends a form", async () => {
  const form = { type: "object", properties: { day: { type: "string", title: "Day" } } };
  show({ answer_type: "form", form });
  fireEvent.change(await screen.findByLabelText(/Day/), { target: { value: "Mon" } });
  fireEvent.click(screen.getByRole("button", { name: "Submit" }));
  expect(await screen.findByText("Got it, thanks")).toBeDefined();
  expect(answer.mock.calls[0]?.[0].body).toEqual({ values: { day: "Mon" } });
});
