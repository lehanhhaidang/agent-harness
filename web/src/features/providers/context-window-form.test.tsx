// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { ContextWindowResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { ContextWindowForm } from "./context-window-form";

const state = vi.hoisted(() => ({
  view: { entered: null, detected: null, used: 32768 } as ContextWindowResponse,
  asked: [] as string[],
  saved: [] as unknown[],
}));

vi.mock("./provider-queries", () => ({
  useContextWindow: (_provider: string, model: string) => {
    state.asked.push(model);
    return { data: state.view, isError: false };
  },
  useSaveContextWindow: () => ({
    isPending: false,
    isError: false,
    mutate: (request: unknown) => state.saved.push(request),
  }),
}));

beforeEach(() => {
  state.asked = [];
  state.saved = [];
});
afterEach(cleanup);

function show(view: ContextWindowResponse) {
  state.view = view;
  return render(
    <I18nextProvider i18n={createI18n("en")}>
      <ToastProvider>
        <ContextWindowForm provider="custom:lan" models={["qwen", "llama"]} />
      </ToastProvider>
    </I18nextProvider>,
  );
}

it("says what is assumed for an unknown model and saves the number an admin enters", () => {
  show({ entered: null, detected: null, used: 32768 });

  expect(screen.getByText(/Not detected\. 32,768 tokens/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Tokens"), { target: { value: "8192" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(state.saved).toEqual([
    { path: { provider: "custom:lan" }, body: { model: "qwen", tokens: 8192 } },
  ]);
});

it("goes back to the detected number when the field is cleared", () => {
  show({ entered: 8000, detected: 128000, used: 8000 });

  expect(screen.getByText("Detected: 128,000 tokens.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Tokens"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(state.saved).toEqual([
    { path: { provider: "custom:lan" }, body: { model: "qwen", tokens: null } },
  ]);
});

it("looks a typed model up only once the admin leaves the field", () => {
  show({ entered: null, detected: null, used: 32768 });
  const model = screen.getByRole("combobox");

  fireEvent.change(model, { target: { value: "mistral" } });
  expect(state.asked).not.toContain("mistral");
  fireEvent.blur(model);
  expect(state.asked).toContain("mistral");
});
