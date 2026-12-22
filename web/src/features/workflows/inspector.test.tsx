// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";
import {
  getWorkflowNodeRunOptions,
  getWorkflowRunOptions,
  getWorkflowRunStateOptions,
  listWorkflowAttemptsOptions,
  listWorkflowPinsOptions,
} from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import type { GraphNode } from "./graph";
import { Inspector } from "./inspector";

afterEach(cleanup);
const node: GraphNode = {
  type: "template",
  key: "show",
  settings: { text: "current" },
  position: { x: 0, y: 0 },
  title: "Show",
  definition: { pinnable: true } as GraphNode["definition"],
};
const graph = { nodes: [node], edges: [] };
const path = { workflow_id: "wf" };
function setup(
  failed = false,
  client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } }),
) {
  client.setQueryData(listWorkflowPinsOptions({ path }).queryKey, []);
  for (const id of ["A", "B"]) {
    const params = { path: { run_id: id } };
    const attempts = [1, 2].map((attempt) => ({
      key: node.key,
      attempt,
      status: "succeeded",
      source: "live",
      ports: {},
      ...(failed
        ? { error_code: "item_type_mismatch", error_message: "Item 54: ['score'] expected number" }
        : {}),
      inputs: { text: id + "-input-" + attempt },
      outputs: { text: id + "-output-" + attempt },
    }));
    client.setQueryData(
      listWorkflowAttemptsOptions(params).queryKey as readonly unknown[],
      attempts,
    );
    const run = {
      id,
      graph: failed
        ? {
            nodes: [
              {
                ...node,
                settings: {
                  source: { node_key: "fetch", port: "out", path: ["body", "rows"] },
                  rules: [{ path: ["score"] }],
                },
              },
            ],
            edges: [{ source: "fetch", target: node.key, handle: "out" }],
          }
        : graph,
      origins: {},
      finished_at: "2026-12-01",
      status: "succeeded",
      nodes: [
        { ...attempts[1], handle: "out", attempts: 2 },
        ...(failed
          ? [
              {
                key: "fetch",
                ports: {},
                handle: "out",
                outputs: {
                  body: {
                    rows: Array.from({ length: 55 }, (_, i) => ({ score: i === 53 ? "bad" : i })),
                  },
                },
              },
            ]
          : []),
      ],
    };
    client.setQueryData(getWorkflowRunOptions(params).queryKey as readonly unknown[], run);
    client.setQueryData(getWorkflowRunStateOptions(params).queryKey as readonly unknown[], {
      ...run,
      nodes: run.nodes.map((step) => ({ items: {}, ...step })),
    });
    for (const step of run.nodes)
      client.setQueryData(
        getWorkflowNodeRunOptions({ path: { run_id: id, key: step.key ?? "" } })
          .queryKey as readonly unknown[],
        step,
      );
  }
  const locale = createI18n("en");
  const ui = (runId: string, step = node, disabled = false) => (
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={locale}>
        <Inspector
          node={step}
          graph={{ ...graph, nodes: [step] }}
          runId={runId}
          onRun={vi.fn<(id: string) => void>()}
          workflowId="wf"
          revision="r1"
          disabled={disabled}
          expanded
          close={vi.fn<() => void>()}
        >
          <input aria-label="draft" />
        </Inspector>
      </I18nextProvider>
    </QueryClientProvider>
  );
  const view = render(ui("A"));
  return (id: string, step = node, disabled = false) => view.rerender(ui(id, step, disabled));
}

const pin = () => screen.getByRole<HTMLButtonElement>("button", { name: "Pin output" });
it("shows one attempt across panels and resets it for a new run without remounting the form", () => {
  const show = setup();
  const field = screen.getByLabelText<HTMLInputElement>("draft");
  fireEvent.change(field, { target: { value: "editing" } });
  expect(pin().disabled).toBe(false);
  fireEvent.change(screen.getByLabelText("Attempt"), { target: { value: "1" } });
  expect(screen.getByText("A-input-1")).toBeTruthy();
  expect(screen.getByText("A-output-1")).toBeTruthy();
  expect(pin().disabled).toBe(true);
  show("B");
  expect(screen.getByText("B-input-2")).toBeTruthy();
  expect(screen.getByText("B-output-2")).toBeTruthy();
  expect(screen.queryByText("A-output-1")).toBeNull();
  expect(screen.getByLabelText<HTMLInputElement>("draft").value).toBe("editing");
  show("A");
  expect(screen.getByText("A-output-2")).toBeTruthy();
});
it("rejects unsaved and outdated snapshots but allows renamed steps", () => {
  const show = setup();
  show("A", node, true);
  expect(pin().disabled).toBe(true);
  show("A", { ...node, settings: { text: "changed" } });
  expect(pin().disabled).toBe(true);
  show("A", { ...node, title: "Renamed" });
  expect(pin().disabled).toBe(false);
});

it("opens the failing input item and retains the selected attempt", () => {
  setup(true);
  fireEvent.change(screen.getByLabelText("Attempt"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect failing item" }));
  expect(screen.getByText("bad")).toBeTruthy();
  expect(screen.getByLabelText<HTMLInputElement>("Item").value).toBe("54");
  expect(screen.getByLabelText<HTMLSelectElement>("Attempt").value).toBe("1");
});

it("ignores a late attempt response after switching runs", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  const show = setup(false, client);
  const queryKey = listWorkflowAttemptsOptions({ path: { run_id: "A" } })
    .queryKey as readonly unknown[];
  let resolve!: () => void;
  const pending = new Promise<void>((done) => {
    resolve = done;
  });
  const response = client.fetchQuery({
    queryKey,
    staleTime: 0,
    queryFn: async () => {
      await pending;
      return [
        {
          key: node.key,
          attempt: 3,
          inputs: { text: "late-input" },
          outputs: { text: "late-output" },
          ports: {},
        },
      ];
    },
  });
  show("B");
  await act(async () => {
    resolve();
    await response;
  });
  expect(client.getQueryData(queryKey)).toEqual([expect.objectContaining({ attempt: 3 })]);
  expect(screen.queryByText("late-output")).toBeNull();
  expect(screen.getByText("B-output-2")).toBeTruthy();
  expect(screen.getByText("B-input-2")).toBeTruthy();
});

it("offers to run the step before when there is no input yet", () => {
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  client.setQueryData(listWorkflowPinsOptions({ path }).queryKey, []);
  const fetchStep: GraphNode = { ...node, key: "fetch", title: "Fetch" };
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <Inspector
          node={node}
          graph={{
            nodes: [fetchStep, node],
            edges: [{ source: "fetch", target: node.key, handle: "out" }],
          }}
          runId={null}
          onRun={vi.fn<(id: string) => void>()}
          workflowId="wf"
          revision="r1"
          disabled={false}
          expanded
          close={vi.fn<() => void>()}
        >
          <input aria-label="draft" />
        </Inspector>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  expect(screen.getByRole("button", { name: "Run “Fetch” first" })).toBeTruthy();
});
