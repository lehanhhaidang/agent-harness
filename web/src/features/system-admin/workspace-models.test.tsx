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
  quotas: vi.fn<Call>(),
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
  useWorkspaceQuotas: () => ({
    isError: false,
    data: {
      usage: {
        agents: { used: 2, limit: 5 },
        knowledge_bases: { used: 0, limit: null },
        documents: { used: 0, limit: null },
        storage_bytes: { used: 0, limit: null },
        monthly_tokens: { used: 250, limit: 1000 },
      },
      own: { agents: null, monthly_tokens: 1000 },
      defaults: { agents: 5 },
    },
  }),
  useSaveWorkspaceQuotas: () => ({ ...idle, mutate: calls.quotas }),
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

it("keeps the default for an emptied limit, and lifts it with 0", () => {
  show();
  expect(screen.getByText("250 of 1,000")).toBeTruthy();
  expect(screen.getByText("Empty: the default, 5.")).toBeTruthy();

  fireEvent.change(screen.getByRole("spinbutton", { name: "Agents" }), { target: { value: "0" } });
  const tokens = screen.getByLabelText("Tokens of lent models per month");
  fireEvent.change(tokens, { target: { value: "" } });
  fireEvent.submit(tokens.closest("form")!);

  expect(calls.quotas.mock.calls[0]?.[0]).toEqual({
    path: { workspace_id: "w1" },
    body: {
      agents: 0,
      knowledge_bases: null,
      documents: null,
      storage_mb: null,
      monthly_tokens: null,
    },
  });
});
