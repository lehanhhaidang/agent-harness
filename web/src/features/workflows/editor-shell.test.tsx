// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactFlowProvider } from "@xyflow/react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import {
  getWorkflowRunOptions,
  getWorkflowRunStateOptions,
  listWorkflowPinsOptions,
  listWorkflowRunsOptions,
  type WorkflowResponse,
} from "@/shared/api";
import { client as api } from "@/shared/api/generated/client.gen";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { Editor } from "./editor-shell";
import type { Graph } from "./graph";

vi.mock("next/navigation", () => ({
  usePathname: () => "/workflows/wf",
  useRouter: () => ({ push: vi.fn<() => void>() }),
}));
vi.mock("@/features/session", () => ({
  useCurrentAdmin: () => ({ workspace_id: "ws", account_id: "me" }),
}));
vi.mock("@/features/setup-agent", () => ({ SetupAgentButton: () => null }));

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "DOMMatrixReadOnly",
    class {
      m22 = 1;
    },
  );
  // Saving never answers, so a changed draft stays unsaved.
  vi.stubGlobal("fetch", () => new Promise(() => undefined));
  window.localStorage.clear();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const definition = (type: string, group: string, aliases: string[] = []) => ({
  type,
  version: 1,
  group,
  aliases,
  input_ports: type === "start" ? [] : ["in"],
  output_ports: ["out"],
  outputs: ["text"],
  collection_fields: [],
  pinnable: false,
});
const draft: Graph = {
  version: 1,
  nodes: [
    { key: "start", type: "start", version: 1, title: "", position: { x: 0, y: 0 }, settings: {} },
    {
      key: "greet",
      type: "template",
      version: 1,
      title: "Greet",
      position: { x: 220, y: 0 },
      settings: { text: "Hello" },
    },
  ],
  edges: [{ source: "start", handle: "out", target: "greet" }],
};
const workflow = {
  id: "wf",
  name: "Orders",
  enabled: false,
  draft,
  draft_updated_at: "r1",
  catalog: [
    definition("start", "flow"),
    definition("template", "data", ["mustache"]),
    definition("limit", "data"),
  ],
} as unknown as WorkflowResponse;

function renderEditor(shown = workflow) {
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  const run = {
    id: "run-1",
    status: "succeeded",
    created_at: "2026-12-01T00:00:00Z",
    finished_at: "2026-12-01T00:00:01Z",
    working_ms: 5,
    graph: draft,
    origins: {},
    nodes: [
      { key: "start", status: "succeeded", attempts: 1, ports: {}, handle: "out", outputs: {} },
      { key: "greet", status: "failed", attempts: 1, ports: {}, handle: null, outputs: null },
    ],
  };
  const path = { workflow_id: "wf" };
  client.setQueryData(listWorkflowRunsOptions({ path }).queryKey as readonly unknown[], [run]);
  client.setQueryData(listWorkflowPinsOptions({ path }).queryKey, []);
  client.setQueryData(
    getWorkflowRunOptions({ path: { run_id: "run-1" } }).queryKey as readonly unknown[],
    run,
  );
  client.setQueryData(
    getWorkflowRunStateOptions({ path: { run_id: "run-1" } }).queryKey as readonly unknown[],
    { ...run, nodes: run.nodes.map((node) => ({ ...node, items: {} })) },
  );
  return render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <ReactFlowProvider>
            <Editor workflow={shown} onRestored={() => undefined} />
          </ReactFlowProvider>
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
}
const cards = (view: ReturnType<typeof renderEditor>) =>
  [...view.container.querySelectorAll<HTMLElement>(".wf-node")].map((card) => card.dataset.kind);

it("opens with the newest run's status on each step", () => {
  const view = renderEditor();
  const status = (kind: string) =>
    view.container.querySelector<HTMLElement>(`[data-kind=${kind}]`)?.dataset.status;
  expect(status("start")).toBe("succeeded");
  expect(status("template")).toBe("failed");
});

it("adds a step found by its alias with the keyboard, then undoes and redoes it", async () => {
  const view = renderEditor();
  const add = screen.getByRole("button", { name: "Add node" });
  add.focus();
  fireEvent.keyDown(add, { key: "+" });
  fireEvent.keyDown(screen.getByLabelText("Search nodes or aliases"), { key: "Escape" });
  expect(document.activeElement).toBe(add);

  fireEvent.keyDown(add, { key: "+" });
  const search = screen.getByLabelText("Search nodes or aliases");
  fireEvent.change(search, { target: { value: "mustache" } });
  fireEvent.keyDown(search, { key: "Enter" });
  await waitFor(() => expect(cards(view)).toEqual(["start", "template", "template"]));
  // Not saved yet: a run would start from the draft before this change.
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Test run" }).disabled).toBe(true);

  fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
  await waitFor(() => expect(cards(view)).toEqual(["start", "template"]));
  fireEvent.keyDown(document.body, { key: "Z", ctrlKey: true, shiftKey: true });
  await waitFor(() => expect(cards(view)).toHaveLength(3));
});

it("copies the selected steps and pastes them, but leaves the keys alone inside a field", async () => {
  const view = renderEditor();
  fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
  let text = "";
  const clipboardData = {
    setData: (_: string, value: string) => (text = value),
    getData: () => text,
  };
  fireEvent.copy(document.body, { clipboardData });
  expect(JSON.parse(text).nodes).toHaveLength(1);
  fireEvent.paste(document.body, { clipboardData });
  await waitFor(() => expect(cards(view)).toEqual(["start", "template", "template"]));
  // The pasted step is the only one selected, so its settings are open.
  const title = await screen.findByLabelText<HTMLInputElement>("Title");
  fireEvent.paste(title, { clipboardData });
  fireEvent.keyDown(title, { key: "z", ctrlKey: true });
  expect(cards(view)).toHaveLength(3);
});

it("turns off only the steps that can pass their input on", async () => {
  const view = renderEditor();
  const off = () => view.container.querySelectorAll(".wf-node[data-disabled]").length;
  fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
  fireEvent.keyDown(document.body, { key: "d" });
  await waitFor(() => expect(off()).toBe(1));
  expect(view.container.querySelector("[data-kind=start][data-disabled]")).toBeNull();
  fireEvent.keyDown(document.body, { key: "d" });
  await waitFor(() => expect(off()).toBe(0));
});

it("runs with Ctrl+Enter, one request at a time", async () => {
  const post = vi.spyOn(api, "post").mockReturnValue(new Promise(() => undefined) as never);
  renderEditor();
  const run = screen.getByRole<HTMLButtonElement>("button", { name: "Test run" });
  expect(run.disabled).toBe(false);
  fireEvent.keyDown(document.body, { key: "Enter", ctrlKey: true });
  await waitFor(() => expect(run.disabled).toBe(true));
  fireEvent.keyDown(document.body, { key: "Enter", ctrlKey: true });
  expect(post).toHaveBeenCalledTimes(1);
  post.mockRestore();
});

it("starts from an empty canvas: a first step brings its trigger, or a trigger is picked", async () => {
  const empty = { ...workflow, draft: { version: 1, nodes: [], edges: [] } } as WorkflowResponse;
  const view = renderEditor(empty);
  expect(screen.queryByRole("button", { name: "Test run" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Add the first step" }));
  const search = screen.getByLabelText("Search nodes or aliases");
  fireEvent.change(search, { target: { value: "mustache" } });
  fireEvent.keyDown(search, { key: "Enter" });
  await waitFor(() => expect(cards(view)).toEqual(["start", "template"]));
  fireEvent.keyDown(document.body, { key: "+" });
  expect(screen.queryByRole("button", { name: /On a schedule/ })).toBeNull();
  cleanup();

  const again = renderEditor(empty);
  fireEvent.click(screen.getByRole("button", { name: "Add the first step" }));
  fireEvent.click(screen.getByRole("button", { name: /On a schedule/ }));
  await waitFor(() => expect(cards(again)).toEqual(["start"]));
  expect(screen.getByRole("button", { name: "Test run" })).toBeDefined();
});
