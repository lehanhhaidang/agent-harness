import { expect, it } from "vitest";

import type { Graph } from "./graph";
import { cardSize } from "./node-size";
import { openingViewport } from "./viewport";

const line = (count: number, step: number): Graph => ({
  nodes: Array.from({ length: count }, (_, i) => ({
    key: i ? `step_${i}` : "start",
    type: i ? "filter" : "start",
    title: "",
    position: { x: i * step, y: 200 },
    settings: {},
  })),
  edges: [],
});
const editor = { width: 1388, height: 700 };

it("W2-12: opens nine steps at a readable zoom with Start clear of the edge", () => {
  const graph = line(9, 280);
  const view = openingViewport(graph, editor);
  expect(view.zoom).toBeGreaterThanOrEqual(0.75);
  const start = graph.nodes[0]!;
  expect(start.position.x * view.zoom + view.x).toBeGreaterThanOrEqual(40);
  const middle = (start.position.y + cardSize(start).height / 2) * view.zoom + view.y;
  expect(middle).toBeCloseTo(editor.height / 2);
});

it("keeps Start clear of the edge on a phone", () => {
  const view = openingViewport(line(9, 280), { width: 390, height: 600 });
  expect(view).toMatchObject({ zoom: 0.75 });
  expect(view.x).toBeGreaterThanOrEqual(40);
});

it("shows a small graph whole, centred, and never enlarged", () => {
  const view = openingViewport(line(3, 220), editor);
  expect(view.zoom).toBe(1);
  expect(view.x + (view.x + 540)).toBeCloseTo(editor.width);
});

it("opens an empty graph at the origin", () => {
  expect(openingViewport({ nodes: [], edges: [] }, editor)).toEqual({ x: 0, y: 0, zoom: 1 });
});
