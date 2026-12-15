// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { SetupWelcome } from "./setup-welcome";

type Options = { onSuccess: () => void };
const check = {
  mutate: vi.fn<(body: unknown, options: Options) => void>(),
  data: undefined as { ok: boolean } | undefined,
  isPending: false,
};
const saveKey = {
  mutateAsync: vi.fn<(body: unknown) => Promise<unknown>>(async () => ({})),
  isPending: false,
  error: null,
};
const update = {
  mutateAsync: vi.fn<(body: unknown) => Promise<unknown>>(async () => ({})),
  isPending: false,
  error: null,
};

vi.mock("@/features/providers", () => ({
  useProviders: () => ({
    data: [
      { name: "openai", label: "OpenAI", model_placeholder: "gpt-4o-mini", configured: false },
    ],
  }),
  useCheckConnection: () => check,
  useSaveCredentials: () => saveKey,
  ConnectionResult: () => null,
}));
vi.mock("./setup-agent-queries", () => ({ useUpdateSetupAgent: () => update }));

function show() {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <SetupWelcome />
    </I18nextProvider>,
  );
}

beforeEach(() => {
  check.data = undefined;
  check.mutate.mockImplementation((_body, options) => {
    check.data = { ok: true };
    options.onSuccess();
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("SetupWelcome", () => {
  it("saves the key only after the connection check passed, then starts the agent with that model", async () => {
    show();
    const save = screen.getByRole("button", { name: "Save and start" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    expect((screen.getByLabelText("Model") as HTMLInputElement).value).toBe("gpt-4o-mini");

    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "sk-test" } });
    fireEvent.click(screen.getByRole("button", { name: "Check connection" }));
    expect(check.mutate).toHaveBeenCalledWith(
      {
        path: { provider: "openai" },
        body: { model: "gpt-4o-mini", values: { api_key: "sk-test" } },
      },
      expect.anything(),
    );
    await waitFor(() => expect(save.disabled).toBe(false));
    fireEvent.click(save);

    await waitFor(() =>
      expect(update.mutateAsync).toHaveBeenCalledWith({
        body: { enabled: true, model: { provider: "openai", model: "gpt-4o-mini" } },
      }),
    );
    expect(saveKey.mutateAsync).toHaveBeenCalledWith({
      path: { provider: "openai" },
      body: { values: { api_key: "sk-test" } },
    });
  });

  it("asks to check again when the key changes after a check", async () => {
    show();
    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "sk-one" } });
    fireEvent.click(screen.getByRole("button", { name: "Check connection" }));
    const save = screen.getByRole("button", { name: "Save and start" }) as HTMLButtonElement;
    await waitFor(() => expect(save.disabled).toBe(false));

    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "sk-two" } });

    expect(save.disabled).toBe(true);
  });
});
