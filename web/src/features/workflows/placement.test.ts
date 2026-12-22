import { expect, it } from "vitest";

import { edgeStatuses } from "./canvas-run";
import type { Graph, GraphNode } from "./graph";
import { summaryOf, type SummaryWords } from "./node-summary";
import { freeSpot, roomInside, spotAfter } from "./placement";

const step = (key: string, x: number, y = 0, extra: Partial<GraphNode> = {}): GraphNode => ({
  key,
  type: "template",
  title: "",
  position: { x, y },
  settings: {},
  ...extra,
});
const graph: Graph = {
  nodes: [step("a", 0), step("b", 220), step("c", 440), step("other", 0, 400)],
  edges: [
    { source: "a", handle: "out", target: "b" },
    { source: "b", handle: "out", target: "c" },
  ],
};

it("moves only the steps after an insertion, and only when they are too close", () => {
  const { at, shift } = roomInside(graph, graph.edges[0]!);
  expect(at).toEqual({ x: 220, y: 0 });
  expect(Object.fromEntries(shift)).toEqual({ b: 220, c: 220 });
  const wide = { ...graph, nodes: [step("a", 0), step("b", 500)] };
  expect(roomInside(wide, graph.edges[0]!).shift.size).toBe(0);
});

it("never puts a new step on top of another one", () => {
  expect(freeSpot(graph.nodes, { x: 220, y: 0 })).toEqual({ x: 220, y: 180 });
  const branch = step("if", 0, 0, { type: "condition" });
  const branches: Graph = { nodes: [branch], edges: [] };
  expect(spotAfter(branches, branch, "true")).toEqual({ x: 220, y: -90 });
  expect(spotAfter(branches, branch, "false")).toEqual({ x: 220, y: 90 });
});

it("tells the taken branch from the skipped one", () => {
  const branches: Graph = {
    nodes: [],
    edges: [
      { source: "if", handle: "true", target: "b" },
      { source: "if", handle: "false", target: "c" },
    ],
  };
  const result = {
    key: "if",
    finished_at: "x",
    handle: "true",
    outputs: { items: [1, 2] },
    ports: {},
  };
  const run = { nodes: [result] } as unknown as Parameters<typeof edgeStatuses>[1];
  expect([...edgeStatuses(branches, run).values()]).toEqual([
    { state: "taken", items: 2 },
    { state: "skipped", items: undefined },
  ]);
  expect(edgeStatuses(branches, run, new Set(["if"])).size).toBe(0);
});

const words: SummaryWords = {
  daily: (time) => `${time} daily`,
  weekdays: (time) => `${time} weekdays`,
  webhook: "webhook",
  manual: "manual",
  seconds: String,
  items: String,
  rounds: String,
  option: String,
};
it.each<[GraphNode["type"], Record<string, unknown>, string]>([
  ["start", { schedule: { cron: "0 9 * * *" } }, "09:00 daily"],
  ["start", { schedule: { cron: "*/5 * * * *" } }, "*/5 * * * *"],
  ["start", {}, "manual"],
  ["http_request", { method: "GET", url: "https://shop.vn/api/orders?day=1" }, "GET …/orders"],
  ["http_request", { method: "GET", url: "" }, ""],
  ["filter", { rules: [{ path: ["don", "tong"], operator: "ge", value: 80 }] }, "tong ≥ 80"],
  ["condition", { rules: [{ left: "a", operator: "is_empty" }, { left: "b" }] }, "a is empty +1"],
  ["sort", { keys: [{ path: ["total"], descending: true }] }, "total ↓"],
  ["remove_duplicates", { keys: [["id"]] }, "id"],
])("summarises %s", (type, settings, expected) => {
  expect(summaryOf(step("s", 0, 0, { type, settings }), words)).toBe(expected);
});
