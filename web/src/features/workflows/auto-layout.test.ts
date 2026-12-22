import { expect, it } from "vitest";

import { arrange } from "./auto-layout";
import type { Graph, GraphNode } from "./graph";
import { createGraphStore, graphOf, withNote, withoutSteps } from "./graph-store";

const step = (key: string, type: GraphNode["type"]): GraphNode => ({
  key,
  type,
  title: "",
  position: { x: 100, y: 100 },
  settings: {},
});
const graph: Graph = {
  nodes: [
    step("start", "start"),
    step("no", "template"),
    step("yes", "template"),
    step("if", "condition"),
  ],
  edges: [
    { source: "if", handle: "false", target: "no" },
    { source: "if", handle: "true", target: "yes" },
    { source: "start", handle: "out", target: "if" },
    { source: "if", handle: "gone", target: "yes" },
  ],
};

it("lays steps out left to right, branches in port order, and keeps Start in place", async () => {
  const places = await arrange(graph);
  const at = (key: string) => places.get(key)!;
  expect(at("start")).toEqual({ x: 100, y: 100 });
  expect(at("if").x).toBeGreaterThanOrEqual(at("start").x + 200);
  expect(at("yes").x).toBeGreaterThanOrEqual(at("if").x + 200);
  expect(at("yes").x).toBe(at("no").x);
  // Room for the card and the two lines below it.
  expect(at("no").y - at("yes").y).toBeGreaterThanOrEqual(164);
});

it("saves a note with only what the admin chose, and undoes it like a step", () => {
  const note = { x: 5, y: 6, text: "Check this", color: "blue", width: 300, height: 200 };
  const store = createGraphStore({ ...graph, notes: [note] });
  expect(graphOf(store.getState()).notes).toEqual([note]);
  store.getState().commit((state) => withoutSteps(state, new Set(["note:0"])));
  expect(graphOf(store.getState()).notes).toBeUndefined();
  store.getState().undo();
  store.getState().commit((state) => withNote(state, { x: 1.4, y: 2 }));
  expect(store.getState().notes.map((item) => item.id)).toEqual(["note:0", "note:1"]);
  expect(graphOf(store.getState()).notes).toEqual([note, { text: "", x: 1, y: 2 }]);
});
