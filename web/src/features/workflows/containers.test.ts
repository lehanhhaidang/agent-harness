import { expect, it } from "vitest";

import { arrange } from "./auto-layout";
import { outdated, stepResults, stepStatuses } from "./canvas-run";
import { copySteps, pasteSteps, readClip } from "./clipboard";
import { containerAt, rehomed } from "./containers";
import { type Graph, type GraphNode, variablesFor, variablesInside } from "./graph";
import { createGraphStore, graphOf, withoutSteps } from "./graph-store";
import { spotAfter } from "./placement";

const step = (key: string, x: number, y = 0, extra: Partial<GraphNode> = {}): GraphNode => ({
  key,
  type: "template",
  version: 1,
  title: "",
  position: { x, y },
  settings: { text: "" },
  definition: { outputs: ["text"] } as GraphNode["definition"],
  ...extra,
});
const inside = { parent: "each" };
const graph: Graph = {
  version: 1,
  nodes: [
    step("start", 0, 90, { type: "start", settings: {} }),
    step("each", 220, 0, { type: "for_each", version: 2, settings: {} }),
    step("after", 820, 90),
    step("a", 60, 80, inside),
    step("b", 280, 80, inside),
  ],
  edges: [
    { source: "start", handle: "out", target: "each" },
    { source: "each", handle: "out", target: "after" },
    { source: "a", handle: "out", target: "b" },
  ],
};
const nodesOf = (store: ReturnType<typeof createGraphStore>) =>
  new Map(graphOf(store.getState()).nodes.map((node) => [node.key, node]));

it("opens and saves a graph with a container without changing it", () => {
  const shuffled = { ...graph, nodes: graph.nodes.toReversed() };
  const store = createGraphStore(shuffled);
  expect(graphOf(store.getState()).nodes.toSorted((a, b) => a.key.localeCompare(b.key))).toEqual(
    graph.nodes.toSorted((a, b) => a.key.localeCompare(b.key)),
  );
  // The canvas draws a container before the steps inside it.
  const order = store.getState().nodes.map((item) => item.id);
  expect(order.indexOf("each")).toBeLessThan(order.indexOf("a"));
});

it("moves a step in and out of a container as one step to undo", () => {
  const store = createGraphStore(graph);
  const drag = (key: string, x: number, y: number) => {
    store.setState(({ nodes }) => ({
      nodes: nodes.map((item) => (item.id === key ? { ...item, position: { x, y } } : item)),
    }));
    store.getState().drop((state) => rehomed(state, new Set([key])));
  };
  drag("after", 400, 100);
  expect(nodesOf(store).get("after")).toMatchObject({
    parent: "each",
    position: { x: 180, y: 100 },
  });
  expect(graphOf(store.getState()).edges).toHaveLength(2);
  store.getState().undo();
  expect(nodesOf(store).get("after")).toMatchObject({ position: { x: 820, y: 90 } });
  expect(graphOf(store.getState()).edges).toHaveLength(3);

  drag("b", 280, 500);
  const out = nodesOf(store).get("b");
  expect(out?.parent).toBeUndefined();
  expect(out?.position).toEqual({ x: 500, y: 500 });
  expect(graphOf(store.getState()).edges.some((edge) => edge.target === "b")).toBe(false);
});

it("never puts a run's end or another container inside a container", () => {
  const { nodes } = createGraphStore(graph).getState();
  expect(containerAt(nodes, { x: 300, y: 100 }, "llm")?.id).toBe("each");
  expect(containerAt(nodes, { x: 300, y: 100 }, "end")).toBeUndefined();
  expect(containerAt(nodes, { x: 300, y: 100 }, "loop")).toBeUndefined();
  expect(containerAt(nodes, { x: 300, y: 900 }, "llm")).toBeUndefined();
});

it("grows to hold a new step and pushes what follows", () => {
  const store = createGraphStore(graph);
  const b = graph.nodes.find((node) => node.key === "b")!;
  const at = spotAfter(graph, b, "out");
  expect(at).toEqual({ x: 500, y: 80 });
  store.getState().commit(({ nodes }) => ({
    nodes: [
      ...nodes,
      {
        id: "c",
        type: "step",
        position: at,
        parentId: "each",
        data: { node: step("c", at.x, at.y, inside) },
      },
    ],
  }));
  expect(nodesOf(store).get("each")?.size).toEqual({ width: 690, height: 280 });
  expect(nodesOf(store).get("after")?.position.x).toBe(1030);
});

it("copies and deletes a container with its steps", () => {
  const catalog = [
    { type: "for_each", version: 2 },
    { type: "template", version: 1 },
  ] as Parameters<typeof readClip>[1];
  const clip = readClip(copySteps(graph, new Set(["each"]))!, catalog)!;
  const pasted = pasteSteps(graph, clip, { x: 220, y: 0 });
  expect(pasted.nodes.map((node) => [node.key, node.parent, node.position])).toEqual([
    ["for_each", undefined, { x: 220, y: 360 }],
    ["template", "for_each", { x: 60, y: 80 }],
    ["template_2", "for_each", { x: 280, y: 80 }],
  ]);
  const alone = readClip(copySteps(graph, new Set(["b"]))!, catalog)!;
  expect(pasteSteps(graph, alone, { x: 0, y: 900 }).nodes[0]?.parent).toBeUndefined();

  const store = createGraphStore(graph);
  store.getState().commit((state) => withoutSteps(state, new Set(["each"])));
  expect([...nodesOf(store).keys()]).toEqual(["start", "after"]);
});

it("tidies the steps inside and sizes the container around them", async () => {
  const places = await arrange(graph);
  expect(places.get("a")).toEqual({ x: 60, y: 80 });
  expect(places.get("b")!.x).toBeGreaterThanOrEqual(260);
  const { x, size } = places.get("each")!;
  expect(size!.width).toBe(places.get("b")!.x + 190);
  expect(places.get("after")!.x).toBeGreaterThanOrEqual(x + size!.width + 100);
});

it("offers the item inside, and the steps inside to the container's own result", () => {
  expect(variablesFor(graph, "b")).toEqual(["item", "index", "start.text", "a.text"]);
  expect(variablesFor(graph, "after")).not.toContain("a.text");
  const each = graph.nodes.find((node) => node.key === "each")!;
  expect(variablesInside(graph, each)).toEqual(["item", "index", "a.text", "b.text"]);
});

it("shows the item that failed, and marks both sides of a container out of date", () => {
  const state = (key: string, status: string) => ({ key, status, items: {}, attempts: 1 });
  const steps = [
    state("each", "succeeded"),
    state("each:10:a", "succeeded"),
    state("each:2:a", "succeeded"),
    state("each:1:b", "failed"),
    state("each:2:b", "succeeded"),
  ] as unknown as Parameters<typeof stepResults>[0];
  expect(stepResults(steps).get("a")?.key).toBe("each:10:a");
  const statuses = stepStatuses(graph, steps, {});
  expect(statuses.get("b")?.state).toBe("failed");
  expect(statuses.get("each")?.state).toBe("succeeded");

  const changed = {
    ...graph,
    nodes: graph.nodes.map((node) =>
      node.key === "b" ? { ...node, settings: { text: "new" } } : node,
    ),
  };
  expect([...outdated(changed, graph)].toSorted()).toEqual(["a", "after", "b", "each"]);
});
