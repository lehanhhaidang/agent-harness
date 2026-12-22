import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { outdated } from "./canvas-run";
import { copySteps, pasteSteps, readClip } from "./clipboard";
import type { Graph, GraphNode } from "./graph";
import { createGraphStore, graphOf, withDisabled, withoutSteps, withStep } from "./graph-store";
import { insertStep } from "./insertion";
import { toFlow } from "./graph";
import type { WorkflowResponse } from "@/shared/api";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

const step = (key: string, x: number, extra: Partial<GraphNode> = {}): GraphNode => ({
  key,
  type: "template",
  version: 1,
  title: "",
  position: { x, y: 0 },
  settings: { text: "" },
  ...extra,
});
const start = step("start", 0, { type: "start", settings: {} });
const initial: Graph = {
  version: 1,
  nodes: [start, step("a", 220)],
  edges: [{ source: "start", handle: "out", target: "a" }],
};

it("undoes and redoes add, move, edit and delete to the exact same graph", () => {
  const store = createGraphStore(initial);
  const json = () => JSON.stringify(graphOf(store.getState()));
  const seen = [json()];

  store.getState().commit(({ nodes }) => ({
    nodes: [...nodes, ...toFlow({ nodes: [step("b", 440)], edges: [] }).nodes],
  }));
  seen.push(json());
  const moving = (dragging: boolean, x: number) =>
    store.setState(({ nodes }) => ({
      nodes: nodes.map((node) =>
        node.id === "b" ? { ...node, dragging, position: { x, y: 60 } } : node,
      ),
    }));
  moving(true, 480);
  moving(false, 520);
  store.getState().settle();
  seen.push(json());
  for (const text of ["h", "hi"])
    store.getState().edit("a text", (state) => withStep(state, "a", { settings: { text } }));
  vi.advanceTimersByTime(600);
  seen.push(json());
  store.getState().commit((state) => withoutSteps(state, new Set(["a", "start"])));
  seen.push(json());
  expect(graphOf(store.getState()).nodes.map((node) => node.key)).toEqual(["start", "b"]);
  expect(graphOf(store.getState()).edges).toEqual([]);

  for (const expected of seen.slice(0, -1).toReversed()) {
    expect(store.getState().canUndo).toBe(true);
    store.getState().undo();
    expect(json()).toBe(expected);
  }
  expect(store.getState().canUndo).toBe(false);
  for (const expected of seen.slice(1)) {
    store.getState().redo();
    expect(json()).toBe(expected);
  }
  expect(store.getState().canRedo).toBe(false);
});

it("keeps typing in two fields apart, and selection out of the history", () => {
  const store = createGraphStore(initial);
  const type = (field: string, change: Partial<GraphNode>) =>
    store.getState().edit(field, (state) => withStep(state, "a", change));
  type("title", { title: "T" });
  type("text", { settings: { text: "x" } });
  store.getState().undo();
  expect(graphOf(store.getState()).nodes[1]).toMatchObject({ title: "T", settings: { text: "" } });
  store.getState().undo();
  store.getState().select(["a"]);
  vi.advanceTimersByTime(600);
  expect(store.getState().canUndo).toBe(false);
  expect(store.getState().canRedo).toBe(true);
});

it("restores the connection and the data source after an insertion is undone", () => {
  const source = { node_key: "start", port: "out", path: ["items"] };
  const store = createGraphStore({
    ...initial,
    nodes: [start, step("a", 220, { type: "sort", settings: { source } })],
  });
  const before = JSON.stringify(graphOf(store.getState()));
  const graph = graphOf(store.getState());
  const definition = {
    input_ports: ["in"],
    output_ports: ["out"],
    collection_fields: ["items"],
  } as GraphNode["definition"];
  const inserted = insertStep(graph, graph.edges[0]!, step("keep", 220, { definition }));
  store.getState().commit(() => toFlow(inserted!.after));
  store
    .getState()
    .commit((state) =>
      withStep(state, "a", { settings: { source: { ...source, node_key: "keep" } } }),
    );
  expect(graphOf(store.getState()).edges).toHaveLength(2);
  store.getState().undo();
  store.getState().undo();
  expect(JSON.stringify(graphOf(store.getState()))).toBe(before);
});

const catalog = [
  { type: "template", version: 1 },
  { type: "filter", version: 1 },
] as WorkflowResponse["catalog"];
const linked: Graph = {
  nodes: [
    start,
    step("template", 220, { settings: { text: "Hi {{start.inputs.name}}" } }),
    step("filter", 440, {
      type: "filter",
      settings: {
        source: { node_key: "template", port: "out", path: ["text"] },
        rules: [{ value: "{{ template.text }} {{template_2.text}}" }],
      },
    }),
  ],
  edges: [
    { source: "start", handle: "out", target: "template" },
    { source: "template", handle: "out", target: "filter" },
  ],
};

it("pastes connected steps with new keys that point at each other", () => {
  const text = copySteps(linked, new Set(["start", "template", "filter"]));
  const clip = readClip(text!, catalog)!;
  const pasted = pasteSteps(linked, clip, { x: 220, y: 0 });
  expect(pasted.nodes.map((node) => node.key)).toEqual(["template_2", "filter_2"]);
  expect(pasted.edges).toEqual([{ source: "template_2", handle: "out", target: "filter_2" }]);
  expect(pasted.nodes[0]?.settings).toEqual({ text: "Hi {{start.inputs.name}}" });
  expect(pasted.nodes[1]?.settings).toEqual({
    source: { node_key: "template_2", port: "out", path: ["text"] },
    rules: [{ value: "{{ template_2.text }} {{template_2.text}}" }],
  });
  // Below the originals, never on top of them.
  expect(pasted.nodes.map((node) => node.position)).toEqual([
    { x: 220, y: 180 },
    { x: 440, y: 180 },
  ]);
});

it("ignores clipboard text that is not usable steps", () => {
  const text = copySteps(linked, new Set(["filter"]))!;
  expect(copySteps(linked, new Set(["start"]))).toBeNull();
  expect(readClip("hello", catalog)).toBeNull();
  expect(readClip("[1]", catalog)).toBeNull();
  expect(readClip(text, [])).toBeNull();
  expect(readClip(text.replace('"settings"', '"other"'), catalog)).toBeNull();
});

it("turns a step off and on without leaving a trace in the saved graph", () => {
  const store = createGraphStore(initial);
  const before = JSON.stringify(graphOf(store.getState()));
  const turn = (disabled: boolean) =>
    store.getState().commit((state) => withDisabled(state, new Set(["a"]), disabled));
  turn(true);
  const off = graphOf(store.getState());
  expect(off.nodes[1]?.disabled).toBe(true);
  expect(outdated(off, initial)).toEqual(new Set(["a"]));
  turn(false);
  expect(JSON.stringify(graphOf(store.getState()))).toBe(before);
  store.getState().undo();
  expect(graphOf(store.getState())).toEqual(off);
});
