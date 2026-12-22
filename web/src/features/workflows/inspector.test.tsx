// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";
import {
  getWorkflowRunOptions,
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
function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  client.setQueryData(listWorkflowPinsOptions({ path }).queryKey, []);
  for (const id of ["A", "B"]) {
    const params = { path: { run_id: id } };
    const attempts = [1, 2].map((attempt) => ({
      key: node.key,
      attempt,
      status: "succeeded",
      source: "live",
      ports: {},
      inputs: { text: id + "-input-" + attempt },
      outputs: { text: id + "-output-" + attempt },
    }));
    client.setQueryData(
      listWorkflowAttemptsOptions(params).queryKey as readonly unknown[],
      attempts,
    );
    client.setQueryData(getWorkflowRunOptions(params).queryKey as readonly unknown[], {
      id,
      graph,
      origins: {},
      finished_at: "2026-12-01",
      status: "succeeded",
      nodes: [{ ...attempts[1], handle: "out", attempts: 2 }],
    });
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
