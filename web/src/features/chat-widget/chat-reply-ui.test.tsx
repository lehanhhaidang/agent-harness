// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { ChatComposer } from "./chat-composer";
import { type AnswerRequest, type DecideRequest, MessageList } from "./message-list";

afterEach(cleanup);

describe("Chat reply UI", () => {
  it("shows animated stop button while busy", () => {
    const { rerender } = render(
      <I18nextProvider i18n={createI18n("en")}>
        <ChatComposer
          busy={true}
          canStop={false}
          onAsk={vi.fn<() => void>()}
          onStop={vi.fn<() => void>()}
        />
      </I18nextProvider>,
    );

    const waiting = screen.getByRole("button", { name: "Stop" });
    expect(waiting.hasAttribute("disabled")).toBe(true);
    expect(waiting.querySelector(".animate-spin")).toBeTruthy();

    rerender(
      <I18nextProvider i18n={createI18n("en")}>
        <ChatComposer
          busy={true}
          canStop={true}
          onAsk={vi.fn<() => void>()}
          onStop={vi.fn<() => void>()}
        />
      </I18nextProvider>,
    );

    const streaming = screen.getByRole("button", { name: "Stop" });
    expect(streaming.hasAttribute("disabled")).toBe(false);
    expect(streaming.querySelector(".animate-ping")).toBeTruthy();
  });

  it("shows thinking dots while waiting for the first token", () => {
    render(
      <I18nextProvider i18n={createI18n("en")}>
        <MessageList
          messages={[{ id: "a1", role: "assistant", text: "", status: "pending" }]}
          onDecide={vi.fn<DecideRequest>()}
          onAnswer={vi.fn<AnswerRequest>()}
        />
      </I18nextProvider>,
    );

    const status = screen.getByRole("status");
    expect(status.textContent).toContain("Thinking");
    expect(status.querySelectorAll(".animate-bounce")).toHaveLength(3);
  });

  it("shows that more is coming while an answer waits for a workflow after a reload", () => {
    render(
      <I18nextProvider i18n={createI18n("en")}>
        <MessageList
          messages={[
            {
              id: "a1",
              role: "assistant",
              text: "Let me check.",
              status: "waiting",
              runId: "r1",
              waiting: { requests: [], outcomes: {} },
            },
          ]}
          onDecide={vi.fn<DecideRequest>()}
          onAnswer={vi.fn<AnswerRequest>()}
        />
      </I18nextProvider>,
    );

    expect(screen.getByRole("status").textContent).toContain("Thinking");
  });
});
