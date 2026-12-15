// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AnsweredQuestionResponse, InputRequest } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { type Answer, AnsweredQuestions, QuestionCard } from "./question-card";

const BASE: InputRequest = {
  request_id: "q1",
  tool: "ask_user",
  approver: "end_user",
  expires_at: new Date(Date.now() + 30 * 60_000).toISOString(),
};
const SECRET = "sk-TOP-SECRET-4242";

function show(request: InputRequest, onAnswer: Answer) {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <QuestionCard request={request} onAnswer={onAnswer} />
    </I18nextProvider>,
  );
}

afterEach(cleanup);

describe("QuestionCard", () => {
  it("asks a yes/no question", async () => {
    const onAnswer = vi.fn<Answer>(async () => "ok");
    show({ ...BASE, kind: "confirm", message: "Send the report?" }, onAnswer);

    expect(screen.getByRole("region", { name: "Send the report?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "No" }));

    await waitFor(() => expect(onAnswer).toHaveBeenCalledWith("q1", "decline", undefined));
  });

  it("sends the option that was clicked", async () => {
    const onAnswer = vi.fn<Answer>(async () => "ok");
    const options = [
      { id: "sales", label: "Sales" },
      { id: "hr", label: "HR" },
    ];
    show({ ...BASE, kind: "choose", message: "Which team?", options }, onAnswer);

    fireEvent.click(screen.getByRole("button", { name: "HR" }));

    await waitFor(() => expect(onAnswer).toHaveBeenCalledWith("q1", "accept", { choice: ["hr"] }));
  });

  it("takes a secret in its own dialog and never shows it in the chat", async () => {
    const onAnswer = vi.fn<Answer>(async () => ({ field: "api_key", rule: "invalid_credential" }));
    const form = {
      type: "object",
      properties: {
        provider: { type: "string", title: "Provider" },
        api_key: { type: "string", format: "secret", title: "API key" },
      },
      required: ["provider", "api_key"],
    };
    show({ ...BASE, kind: "form", message: "Add a provider key", form }, onAnswer);

    fireEvent.change(screen.getByLabelText("Provider *"), { target: { value: "openai" } });
    fireEvent.click(screen.getByRole("button", { name: "Enter API key" }));
    const dialog = await screen.findByRole("dialog", { name: "API key" });
    const input = dialog.querySelector("input[type=password]") as HTMLInputElement;
    fireEvent.change(input, { target: { value: SECRET } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByText("Entered")).toBeTruthy();
    expect(document.body.textContent).not.toContain(SECRET);
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(onAnswer).toHaveBeenCalledWith("q1", "accept", {
        provider: "openai",
        api_key: SECRET,
      }),
    );
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Check API key: invalid_credential",
    );
  });
});

describe("AnsweredQuestions", () => {
  it("shows what was answered, with secret values hidden", () => {
    const questions: AnsweredQuestionResponse[] = [
      {
        kind: "choose",
        message: "Which team?",
        options: [{ id: "hr", label: "HR" }],
        action: "accept",
        content: { choice: ["hr"] },
      },
      {
        kind: "form",
        message: "Add a key",
        form: { properties: { api_key: { type: "string", format: "secret", title: "API key" } } },
        action: "accept",
        content: { api_key: "provided" },
      },
      { kind: "confirm", message: "Send it?", action: "cancel", timed_out: true },
    ];
    render(
      <I18nextProvider i18n={createI18n("en")}>
        <AnsweredQuestions questions={questions} />
      </I18nextProvider>,
    );

    const lines = screen.getAllByRole("listitem").map((line) => line.textContent);
    expect(lines).toEqual([
      "Which team? You answered: HR",
      "Add a key You answered: API key: ••••",
      "Send it? Nobody answered in time.",
    ]);
  });
});
