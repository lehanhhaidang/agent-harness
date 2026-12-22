// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { getWorkflowForm, submitWorkflowForm } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { WorkflowFormPage } from "./workflow-form-page";

vi.mock("@/shared/api", async (original) => ({
  ...(await original<typeof import("@/shared/api")>()),
  getWorkflowForm: vi.fn<typeof getWorkflowForm>(),
  submitWorkflowForm: vi.fn<typeof submitWorkflowForm>(),
}));

const form = {
  title: "Contact us",
  description: "We answer in a day.",
  fields: {
    type: "object",
    properties: { name: { type: "string", title: "Your name" }, age: { type: "number" } },
    required: ["name"],
  },
};

function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nextProvider i18n={createI18n("en")}>
        <WorkflowFormPage token="secret" />
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

const sentBodies = () => vi.mocked(submitWorkflowForm).mock.calls.map(([options]) => options.body);

beforeEach(() => {
  vi.mocked(getWorkflowForm).mockResolvedValue({ data: form } as never);
  vi.mocked(submitWorkflowForm).mockResolvedValue({ data: { run_id: "r" } } as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("sends a retry as the same submission and a second form as a new one", async () => {
  vi.mocked(submitWorkflowForm).mockRejectedValueOnce({ code: "too_many_runs", message: "" });
  open();
  fireEvent.change(await screen.findByLabelText(/Your name/), { target: { value: "An" } });
  fireEvent.change(screen.getByLabelText(/age/), { target: { value: "30" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Too many");

  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.click(await screen.findByRole("button", { name: "Send another" }));
  fireEvent.change(await screen.findByLabelText(/Your name/), { target: { value: "Bo" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByRole("status");

  const [first, retry, second] = sentBodies();
  expect(first?.values).toEqual({ name: "An", age: 30 });
  expect(retry?.submission_id).toBe(first?.submission_id);
  expect(second?.submission_id).not.toBe(first?.submission_id);
  expect(second?.values).toEqual({ name: "Bo" });
});

it("says so when the form is not there", async () => {
  vi.mocked(getWorkflowForm).mockRejectedValue({ code: "not_found", message: "Not found." });
  open();
  expect((await screen.findByRole("alert")).textContent).toContain("turned off");
});
