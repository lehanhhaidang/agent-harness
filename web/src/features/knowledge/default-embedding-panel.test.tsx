// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { DefaultEmbeddingResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { DefaultEmbeddingPanel } from "./default-embedding-panel";

const server = vi.hoisted(() => ({
  current: null as unknown,
  result: undefined as unknown,
  sent: [] as unknown[],
}));

vi.mock("@/features/providers", () => ({ checkResultText: () => "providers.check.auth" }));
vi.mock("./knowledge-queries", () => ({
  useEmbeddingProviders: () => ({
    isError: false,
    data: [{ name: "openai", label: "OpenAI", configured: true, suggested_models: ["small"] }],
  }),
  useDefaultEmbedding: () => ({ isError: false, data: server.current }),
  useSetDefaultEmbedding: () => ({
    isPending: false,
    isError: false,
    data: server.result,
    mutate: ({ body }: { body: unknown }) => server.sent.push(body),
  }),
}));

const automatic: DefaultEmbeddingResponse = {
  automatic: true,
  embedding: { provider: "openai", model: "small" },
};

beforeEach(() => {
  server.current = automatic;
  server.result = undefined;
  server.sent = [];
});
afterEach(cleanup);

function show() {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <ToastProvider>
        <DefaultEmbeddingPanel />
      </ToastProvider>
    </I18nextProvider>,
  );
  return () => fireEvent.click(screen.getByRole("button", { name: "Test and save" }));
}

it("says which model automatic uses, and sends no choice for it", () => {
  const save = show();
  expect(screen.getByText(/start with small/)).not.toBeNull();
  save();
  expect(server.sent).toEqual([{ embedding: null }]);
});

it("sends the chosen model and shows why it was not saved", () => {
  server.current = { ...automatic, automatic: false };
  server.result = { ok: false, error_kind: "auth", default: server.current };
  const save = show();
  save();
  expect(server.sent).toEqual([{ embedding: { provider: "openai", model: "small" } }]);
  expect(screen.getByText(/Not saved\. The provider rejected the key/)).not.toBeNull();
});
