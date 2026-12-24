// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { listWorkflowMarksQueryKey } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import type { GraphNode } from "./graph";
import { NodePanel } from "./node-panel";

afterEach(cleanup);

function show(settings: Record<string, unknown>, value: string | null = "2026-12-24") {
  const node: GraphNode = {
    key: "new",
    type: "remove_duplicates",
    title: "",
    position: { x: 0, y: 0 },
    settings: { keys: [["id"]], last: false, ...settings },
  };
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const marks = [
    { node: "other", mode: "higher", value: "7" },
    { node: "new", mode: "later", value },
  ];
  client.setQueryData(listWorkflowMarksQueryKey({ path: { workflow_id: "w" } }), marks as never);
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <NodePanel
          node={node}
          graph={{ version: 1, nodes: [node], edges: [] }}
          problems={[]}
          workflowId="w"
          onChange={vi.fn<() => void>()}
          onLeave={vi.fn<() => void>()}
          onDelete={vi.fn<() => void>()}
        />
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

it("shows how far earlier runs got, and lets it be forgotten", () => {
  show({ persistent: true, mode: "later" });
  expect(screen.getByText("Newest so far: 2026-12-24")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Start over" })).toBeTruthy();
  // Which of two equal keys to keep has no meaning here.
  expect(screen.queryByText("Keep last")).toBeNull();
});

it("says nothing about earlier runs when it does not compare with them", () => {
  show({ persistent: false, mode: "later" });
  expect(screen.queryByText(/Newest so far/)).toBeNull();
  expect(screen.queryByText("Keep items")).toBeNull();
  cleanup();
  show({ persistent: true });
  expect(screen.getByText("Keep items")).toBeTruthy();
  expect(screen.queryByText(/Newest so far/)).toBeNull();
});

it("shows nothing before a first run ended", () => {
  show({ persistent: true, mode: "later" }, null);
  expect(screen.queryByText(/Newest so far/)).toBeNull();
});
