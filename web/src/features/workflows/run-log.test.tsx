// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactFlowProvider } from "@xyflow/react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { client as api } from "@/shared/api/generated/client.gen";
import { createI18n } from "@/shared/i18n";

import type { Graph } from "./graph";
import { RunLog } from "./run-log";

const RUN = "3f0c1f5e-7c1b-4b52-9d38-0a4b7a1f7c11";
const WORKFLOW = "8a5a0e0e-6a57-4d4e-8a0b-5f3c2f1d9b22";
const step = (key: string, title: string) => ({
  key,
  type: "template" as const,
  version: 1,
  title,
  position: { x: 0, y: 0 },
  settings: {},
});
const graph: Graph = { nodes: [step("a", "Fetch"), step("b", "Greet")], edges: [] };
const state = (key: string, status: string, items: Record<string, number>) => ({
  key,
  status,
  handle: "out",
  items,
  attempts: 1,
  error_code: null,
  started_at: "2026-12-01T00:00:00Z",
  finished_at: status === "running" ? null : "2026-12-01T00:00:01Z",
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** Answers the API by path and records what was asked for. */
function serve() {
  const asked: string[] = [];
  let polls = 0;
  const answer = (path: string) => {
    if (path.endsWith("/state")) {
      polls += 1;
      const done = polls > 1;
      return {
        status: done ? "succeeded" : "running",
        error_code: null,
        finished_at: done ? "2026-12-01T00:00:01Z" : null,
        nodes: [
          state("a", "succeeded", { out: 3 }),
          state("b", done ? "succeeded" : "running", {}),
        ],
      };
    }
    if (path.includes("/nodes/"))
      return {
        ...state("a", "succeeded", {}),
        error_message: null,
        input_tokens: 0,
        output_tokens: 0,
        inputs: {},
        outputs: { text: "payload of Fetch" },
        ports: {},
      };
    if (path.endsWith(`/runs/${RUN}`)) return { id: RUN, graph, origins: {}, nodes: [] };
    return [];
  };
  vi.spyOn(api, "get").mockImplementation(((options: {
    url: string;
    path?: Record<string, string>;
  }) => {
    const path = options.url.replaceAll(/\{(\w+)\}/g, (_, name: string) =>
      String(options.path?.[name]),
    );
    asked.push(path);
    return Promise.resolve({ data: answer(path) });
  }) as unknown as typeof api.get);
  return (part: string) => asked.filter((path) => path.endsWith(part)).length;
}

it("polls only the run's state, and loads only the data of the step on screen", async () => {
  const count = serve();
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <I18nextProvider i18n={createI18n("en")}>
        <ReactFlowProvider>
          <RunLog
            workflowId={WORKFLOW}
            runId={RUN}
            graph={graph}
            open
            onOpenChange={vi.fn<() => void>()}
            onRun={vi.fn<() => void>()}
            onOpenStep={vi.fn<() => void>()}
          />
        </ReactFlowProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  const list = await screen.findByRole("list", { name: "Steps of this run" });
  const row = await within(list).findByRole("button", { name: /Fetch/ });
  expect(row.textContent).toContain("3 items");
  await waitFor(() => expect(count("/state")).toBe(2), { timeout: 3000 });
  expect(count(`/runs/${RUN}`)).toBe(1);
  const opened = count("/nodes/a") + count("/nodes/b");
  expect(opened).toBeLessThanOrEqual(1);

  fireEvent.click(row);
  expect(await screen.findByText("payload of Fetch")).toBeTruthy();
  expect(count("/nodes/a")).toBe(1);
});

it("resizes with the arrow keys", () => {
  serve();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nextProvider i18n={createI18n("en")}>
        <ReactFlowProvider>
          <RunLog
            workflowId={WORKFLOW}
            runId={null}
            graph={graph}
            open
            onOpenChange={vi.fn<() => void>()}
            onRun={vi.fn<() => void>()}
            onOpenStep={vi.fn<() => void>()}
          />
        </ReactFlowProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  const handle = screen.getByRole("separator", { name: "Resize the run log" });
  const height = () => Number(handle.getAttribute("aria-valuenow"));
  const before = height();
  fireEvent.keyDown(handle, { key: "ArrowUp" });
  expect(height()).toBeGreaterThan(before);
});
