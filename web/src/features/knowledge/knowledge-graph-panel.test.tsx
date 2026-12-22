// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { KnowledgeGraphResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { KnowledgeGraphPanel } from "./knowledge-graph-panel";

const OFF: KnowledgeGraphResponse = {
  enabled: false,
  provider: "openai",
  model: "small",
  guidance: "",
  ready: 0,
  building: 0,
  failed: 0,
  waiting: 2,
  outdated: 0,
  passages: 40,
  passages_to_build: 40,
  error: null,
};

const state = vi.hoisted(() => ({ graph: {} as unknown, saved: [] as unknown[], rebuilt: 0 }));

vi.mock("@/features/providers", () => ({ ModelChoiceFields: () => null }));
vi.mock("./knowledge-graph-queries", () => ({
  useKnowledgeGraph: () => ({ isError: false, data: state.graph }),
  useSaveKnowledgeGraph: () => ({
    mutate: ({ body }: { body: unknown }) => state.saved.push(body),
    reset: () => {},
    isPending: false,
    error: null,
  }),
  useRebuildKnowledgeGraph: () => ({
    mutate: () => (state.rebuilt += 1),
    reset: () => {},
    isPending: false,
    error: null,
  }),
}));

function show(graph: Partial<KnowledgeGraphResponse>, hasEmbedding = true) {
  state.graph = { ...OFF, ...graph };
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <KnowledgeGraphPanel kbId="kb" hasEmbedding={hasEmbedding} />
    </I18nextProvider>,
  );
}

const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });

beforeEach(() => {
  state.saved = [];
  state.rebuilt = 0;
});
afterEach(cleanup);

it("says how many model calls building takes before it turns on", () => {
  show({});
  fireEvent.click(button("Turn on"));

  const dialog = screen.getByRole("dialog");
  expect(dialog.textContent).toContain("40");
  expect(state.saved).toEqual([]);

  fireEvent.click(within(dialog).getByRole("button", { name: "Turn on" }));
  expect(state.saved).toEqual([
    { enabled: true, provider: "openai", model: "small", guidance: "" },
  ]);
});

it("cannot turn on without a model or an embedding model", () => {
  show({ model: null });
  expect(button("Turn on").disabled).toBe(true);
  cleanup();

  show({}, false);
  expect(button("Turn on").disabled).toBe(true);
});

it("offers a rebuild for failed documents and shows why they failed", () => {
  show({ enabled: true, ready: 1, waiting: 0, failed: 1, error: "The quota is used up." });

  expect(screen.getByRole("status").textContent).toContain("The quota is used up.");
  fireEvent.click(button("Build again"));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Build again" }));
  expect(state.rebuilt).toBe(1);
});

it("saves changed guidance and offers no rebuild when nothing needs one", () => {
  show({ enabled: true, ready: 2, waiting: 0 });
  expect(screen.queryByRole("button", { name: "Build again" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

  fireEvent.change(screen.getByRole("textbox"), { target: { value: "- Party: who signs" } });
  fireEvent.click(button("Save"));

  expect(state.saved).toMatchObject([{ enabled: true, guidance: "- Party: who signs" }]);
});
