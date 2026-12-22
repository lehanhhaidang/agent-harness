// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { getWorkflowVersionQueryKey, type WorkflowResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import type { Graph } from "./graph";
import { UnpublishedChanges } from "./unpublished-changes";

afterEach(cleanup);

const graph = (days: number): Graph => ({
  version: 1,
  nodes: [
    {
      key: "crawl",
      type: "tool",
      version: 1,
      title: "Crawl settings",
      position: { x: 0, y: 0 },
      settings: { tool: "crawl", arguments: { window_days: days } },
    },
  ],
  edges: [],
});

function show(draft: Graph, published: number | null = 5, saving = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (published !== null)
    client.setQueryData(
      getWorkflowVersionQueryKey({ path: { workflow_id: "wf", version: published } }),
      {
        version: published,
        published_by: null,
        published_at: new Date(),
        graph: graph(1),
      } as never,
    );
  const workflow = { id: "wf", published_version: published } as WorkflowResponse;
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <UnpublishedChanges
          workflow={workflow}
          graph={draft}
          saving={saving}
          onRestored={vi.fn<() => void>()}
        />
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

it("stays hidden while the draft matches, and before the first publish", () => {
  show(graph(1));
  expect(screen.queryByRole("button")).toBeNull();
  cleanup();
  show(graph(7), null);
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows which setting changed, with its old and new value", async () => {
  show(graph(7));
  fireEvent.click(screen.getByRole("button", { name: "1 unpublished change" }));
  const dialog = await screen.findByRole("dialog");
  expect(dialog.textContent).toContain("Changes since version 5");
  expect(dialog.textContent).toContain("Crawl settings");
  expect(dialog.textContent).toContain("Arguments · window_days");
  expect(dialog.textContent).toContain("Published: 1");
  expect(dialog.textContent).toContain("Draft: 7");
});

it("asks before discarding, and waits for the draft to be saved", async () => {
  show(graph(7));
  fireEvent.click(screen.getByRole("button", { name: "1 unpublished change" }));
  fireEvent.click(await screen.findByRole("button", { name: "Discard changes" }));
  expect(await screen.findByText("Discard all changes?")).toBeTruthy();
  cleanup();
  show(graph(7), 5, true);
  fireEvent.click(screen.getByRole("button", { name: "1 unpublished change" }));
  const discard = await screen.findByRole<HTMLButtonElement>("button", { name: "Discard changes" });
  expect(discard.disabled).toBe(true);
});
