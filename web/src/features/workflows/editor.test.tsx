// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";
import type { WorkflowResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { NodePicker, matchingNodes } from "./node-picker";
import { type Graph, fromFlow, toFlow } from "./graph";
import { outdated } from "./canvas-run";
import { useAutosave } from "./use-autosave";
import { droppedPath } from "./rule-settings";

const save = vi.hoisted(() => ({
  mutate:
    vi.fn<
      (
        variables: { body: { expected_draft_updated_at: string; graph: Graph } },
        options: { onSuccess: (result: { updated_at: string; problems: never[] }) => void },
      ) => void
    >(),
  isPending: false,
  isError: false,
  error: {} as unknown,
  reset: vi.fn<() => void>(),
}));
vi.mock("./workflow-queries", () => ({ useSaveWorkflowDraft: () => save }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  save.isPending = false;
  save.isError = false;
  save.mutate.mockClear();
});

const graph: Graph = {
  version: 1,
  nodes: ["start", "merge", "end"].map((key, i) => ({
    key,
    version: 1,
    type: key as "start" | "merge" | "end",
    title: key,
    settings: {},
    position: { x: i * 200, y: 0 },
  })),
  edges: [
    ...["a", "b"].map((target_port) => ({
      source: "start",
      target: "merge",
      handle: "out",
      target_port,
    })),
    { source: "merge", target: "end", handle: "out" },
  ],
};

it("retains both input handles and only invalidates affected results", () => {
  const flow = toFlow(graph);
  expect(new Set(flow.edges.map((e) => e.id)).size).toBe(3);
  const current = fromFlow(flow.nodes, flow.edges);
  expect(current).toEqual(graph);
  current.nodes[0]!.title = "Renamed";
  expect(outdated(current, graph).size).toBe(0);
  current.nodes[1]!.settings = { join: "left" };
  expect([...outdated(current, graph)]).toEqual(["merge", "end"]);
});

it("keeps numeric row indices and literal dots on a drag", () => {
  const binding = { node_key: "start", port: "out", path: ["rows", 0, "a.b"], kind: "number" };
  expect(droppedPath(JSON.stringify(binding))).toEqual(binding);
  expect(droppedPath("not JSON")).toBeNull();
});

it("selects by alias from a thousand catalog entries with the keyboard", () => {
  const catalog = Array.from({ length: 1000 }, (_, i) => ({
    type: i === 999 ? "filter" : "kind" + i,
    aliases: i === 999 ? ["where"] : [],
    version: 1,
    group: "data",
  })) as WorkflowResponse["catalog"];
  const pick = vi.fn<(kind: string) => void>();
  const close = vi.fn<() => void>();
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <NodePicker
        catalog={matchingNodes(catalog, "where", (k) => k)}
        onPick={pick}
        close={close}
        recent={[]}
        favorites={[]}
        toggle={vi.fn<(kind: string) => void>()}
      />
    </I18nextProvider>,
  );
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "where" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(pick).toHaveBeenCalledWith("filter");
  fireEvent.keyDown(input, { key: "Escape" });
  expect(close).toHaveBeenCalledOnce();
});

it("queues the next snapshot against the acknowledged revision and blocks conflicts", () => {
  vi.useFakeTimers();
  const { result, rerender } = renderHook((draft) => useAutosave("id", draft, "r1"), {
    initialProps: graph,
  });
  const first = { ...graph, notes: [{ x: 0, y: 0, text: "first" }] };
  rerender(first);
  expect(result.current.status).toBe("saving");
  act(() => vi.advanceTimersByTime(700));
  expect(save.mutate.mock.calls[0]![0].body.expected_draft_updated_at).toBe("r1");
  save.isPending = true;
  const second = { ...graph, notes: [{ x: 0, y: 0, text: "second" }] };
  rerender(second);
  act(() => vi.advanceTimersByTime(1000));
  expect(save.mutate).toHaveBeenCalledOnce();
  save.isPending = false;
  act(() => save.mutate.mock.calls[0]![1].onSuccess({ updated_at: "r2", problems: [] }));
  act(() => vi.advanceTimersByTime(700));
  expect(save.mutate.mock.calls[1]![0].body).toEqual({
    expected_draft_updated_at: "r2",
    graph: second,
  });
  save.isError = true;
  save.error = { code: "draft_conflict" };
  rerender(second);
  expect(result.current.status).toBe("conflict");
  act(() => vi.advanceTimersByTime(2000));
  expect(save.mutate).toHaveBeenCalledTimes(2);
});
