// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { I18nProvider } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { WorkspaceModelsPage } from "./workspace-models-page";

type Call = (variables: unknown, options?: unknown) => void;
const calls = vi.hoisted(() => ({
  add: vi.fn<Call>(),
  remove: vi.fn<Call>(),
  tokens: vi.fn<Call>(),
}));
const state = vi.hoisted(() => ({ removeError: null as unknown }));
const idle = { mutate: vi.fn<Call>(), reset: () => {}, isError: false, isPending: false };

vi.mock("./system-queries", () => ({
  useSystemCredentials: () => ({
    data: [{ id: "k1", provider: "openai", label: "Main key", values: {}, models: 1 }],
  }),
  useWorkspaceModels: () => ({
    data: {
      workspace_name: "Interviewer",
      models: [
        {
          id: "m1",
          alias: "Fast",
          kind: "chat",
          credential_id: "k1",
          credential_label: "Main key",
          provider: "openai",
          upstream_model: "gpt-x",
        },
      ],
      monthly_tokens: 1000,
      used_tokens: 250,
      usage: [],
    },
  }),
  useAddWorkspaceModel: () => ({ ...idle, mutate: calls.add }),
  useChangeWorkspaceModel: () => idle,
  useRemoveWorkspaceModel: () => ({
    ...idle,
    mutate: calls.remove,
    isError: state.removeError !== null,
    error: state.removeError,
  }),
  useCheckSystemCredential: () => idle,
  useSetMonthlyTokens: () => ({ ...idle, mutate: calls.tokens }),
}));

function show() {
  render(
    <I18nProvider language="en">
      <ToastProvider>
        <WorkspaceModelsPage workspaceId="w1" />
      </ToastProvider>
    </I18nProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  state.removeError = null;
});
afterEach(cleanup);

it("lends a model under a name of the operator's choice", () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "Add model" }));
  const dialog = within(screen.getByRole("dialog"));

  fireEvent.change(dialog.getByLabelText("Name in the workspace"), { target: { value: "Smart" } });
  fireEvent.change(dialog.getByLabelText("Model at the provider"), { target: { value: "gpt-y" } });
  fireEvent.submit(dialog.getByLabelText("Name in the workspace").closest("form")!);

  expect(calls.add.mock.calls[0]?.[0]).toEqual({
    path: { workspace_id: "w1" },
    body: { alias: "Smart", kind: "chat", credential_id: "k1", upstream_model: "gpt-y" },
  });
});

it("names what uses a model before removing it anyway", () => {
  state.removeError = {
    code: "managed_model_in_use",
    used_by: [{ kind: "agent", id: "a1", name: "Helper" }],
  };
  show();

  expect(screen.getByRole("alert").textContent).toContain("Helper");
  fireEvent.click(screen.getByRole("button", { name: "Remove anyway" }));

  expect(calls.remove.mock.calls[0]?.[0]).toEqual({
    path: { workspace_id: "w1", model_id: "m1" },
    query: { force: true },
  });
});

it("removes the monthly limit when the field is emptied", () => {
  show();
  expect(screen.getByText("250 of 1,000 used")).toBeTruthy();

  const limit = screen.getByLabelText("Monthly limit");
  fireEvent.change(limit, { target: { value: "" } });
  fireEvent.submit(limit.closest("form")!);

  expect(calls.tokens.mock.calls[0]?.[0]).toEqual({
    path: { workspace_id: "w1" },
    body: { monthly_tokens: null },
  });
});
