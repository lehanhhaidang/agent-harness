// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createI18n } from "@/shared/i18n";
import type { Graph, GraphNode } from "./graph";
import { RunDialog } from "./run-panel";

const { plan, start } = vi.hoisted(() => ({
  plan: vi.fn<(params: { body: Record<string, unknown> }) => Promise<unknown>>(),
  start: vi.fn<(params: { body: Record<string, unknown> }) => Promise<unknown>>(),
}));
vi.mock("@/shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api")>()),
  planWorkflowTestMutation: () => ({ mutationFn: plan }),
  runWorkflowTestMutation: () => ({ mutationFn: start }),
}));

const started = vi.fn<(id: string) => void>();
beforeEach(() => {
  plan.mockReset();
  start.mockReset().mockResolvedValue({ run_id: "run1" });
  started.mockReset();
});
afterEach(cleanup);

const step = (key: string, extra: object = {}) => ({
  key,
  source: "execute",
  effect: "none",
  costly: false,
  run_id: null,
  finished_at: null,
  ...extra,
});
const found = (steps: object[], needs_confirmation = false) => ({
  plan_id: "plan1",
  needs_confirmation,
  steps,
});
const node = (key: string, type: GraphNode["type"], settings = {}): GraphNode => ({
  key,
  type,
  title: `Title of ${key}`,
  position: { x: 0, y: 0 },
  settings,
});

function show(nodes: GraphNode[] = [], target?: string, disabled = false) {
  const graph: Graph = { nodes, edges: [] };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nextProvider i18n={createI18n("en")}>
        <RunDialog
          workflowId="wf"
          graph={graph}
          disabled={disabled}
          revision="r2"
          target={target}
          onStarted={started}
        >
          Go
        </RunDialog>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  return screen.getByRole("button", { name: "Go" });
}

it("does nothing while the draft is saving", () => {
  fireEvent.click(show([], undefined, true));
  expect(plan).not.toHaveBeenCalled();
});

it("runs one step in one click, once however often it is pressed", async () => {
  plan.mockResolvedValue(found([step("a", { source: "previous" }), step("b")]));
  const button = show([], "b");
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() => expect(started).toHaveBeenCalledWith("run1"));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(start).toHaveBeenCalledTimes(1);
  expect(start.mock.calls[0]![0].body).toMatchObject({
    mode: "node",
    target: "b",
    expected_draft_updated_at: "r2",
    plan_id: "plan1",
    confirm_actions: false,
    request_id: expect.any(String),
  });
});

it("names what it would really do and waits for a yes", async () => {
  plan.mockResolvedValue(
    found([step("fetch", { source: "sample" }), step("post", { effect: "write" })], true),
  );
  fireEvent.click(show([node("fetch", "http_request"), node("post", "send")]));
  const confirm = await screen.findByRole("button", { name: "Run for real" });
  expect(screen.getByRole("listitem").textContent).toBe("Title of post");
  expect(screen.getByText(/test data from: Title of fetch/)).toBeTruthy();
  expect(start).not.toHaveBeenCalled();

  fireEvent.submit(confirm.closest("form")!);
  fireEvent.submit(confirm.closest("form")!);
  await waitFor(() => expect(started).toHaveBeenCalledWith("run1"));
  expect(start).toHaveBeenCalledTimes(1);
  expect(start.mock.calls[0]![0].body.confirm_actions).toBe(true);
});

const asking = node("start", "start", {
  inputs: {
    properties: { count: { type: "integer", title: "How many" } },
    required: ["count"],
  },
});

it("asks for the Start input, sends typed values and remembers them", async () => {
  plan.mockRejectedValueOnce({ code: "invalid_inputs" });
  plan.mockResolvedValue(found([step("start")]));
  fireEvent.click(show([asking]));
  const field = await screen.findByLabelText("How many *");
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.change(field, { target: { value: "3" } });
  fireEvent.submit(field.closest("form")!);
  await waitFor(() => expect(started).toHaveBeenCalledWith("run1"));
  expect(start.mock.calls[0]![0].body.inputs).toEqual({ count: 3 });

  fireEvent.click(screen.getByRole("button", { name: "Go" }));
  expect(((await screen.findByLabelText("How many *")) as HTMLInputElement).value).toBe("3");
});

it("does not ask for input when Start's earlier result is used", async () => {
  plan.mockResolvedValue(found([step("start", { source: "previous" }), step("b")]));
  fireEvent.click(show([asking], "b"));
  await waitFor(() => expect(started).toHaveBeenCalledWith("run1"));
});

it("says in words why a run was refused", async () => {
  plan.mockRejectedValue({ code: "pin_schema_mismatch", message: "pin_schema_mismatch" });
  fireEvent.click(show());
  expect(await screen.findByText(/pinned data no longer fits/)).toBeTruthy();
});
