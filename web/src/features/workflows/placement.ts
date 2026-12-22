import { type Graph, type GraphEdge, type GraphNode, handlesOf } from "./graph";
import { CARD_LABEL_HEIGHT, CARD_SIZE, cardSize, STEP_X, STEP_Y } from "./node-size";

type XY = { x: number; y: number };

/** `key` and every step after it. */
export function downstreamOf(graph: Graph, key: string): Set<string> {
  const seen = new Set([key]);
  for (const current of seen)
    for (const edge of graph.edges) if (edge.source === current) seen.add(edge.target);
  return seen;
}

/** How far down a group of steps has to move so none of them covers a step already there. */
export function groupSpot(nodes: GraphNode[], group: Pick<GraphNode, "position">[]): number {
  let down = 0;
  const covered = () =>
    group.some(({ position: { x, y } }) =>
      nodes.some(
        (node) =>
          Math.abs(node.position.x - x) < CARD_SIZE &&
          y + down < node.position.y + cardSize(node).height + CARD_LABEL_HEIGHT &&
          node.position.y < y + down + CARD_SIZE + CARD_LABEL_HEIGHT,
      ),
    );
  while (covered()) down += STEP_Y;
  return down;
}

/** `at`, or the first place below it where a card does not cover another one. */
export function freeSpot(nodes: GraphNode[], at: XY): XY {
  return { x: at.x, y: at.y + groupSpot(nodes, [{ position: at }]) };
}

/** Where the step after an output goes: one step to the right, branches spread around their source. */
export function spotAfter(graph: Graph, source: GraphNode, port: string): XY {
  const ports = handlesOf(source);
  const offset = Math.max(0, ports.indexOf(port)) - (ports.length - 1) / 2;
  return freeSpot(graph.nodes, {
    x: source.position.x + STEP_X,
    y: source.position.y + offset * STEP_Y,
  });
}

/**
 * Where a step inserted into `edge` goes, and how far the steps after it move right to make room. Steps already far
 * enough apart stay where they are.
 */
export function roomInside(graph: Graph, edge: GraphEdge): { at: XY; shift: Map<string, number> } {
  const source = graph.nodes.find((node) => node.key === edge.source)?.position ?? { x: 0, y: 0 };
  const target = graph.nodes.find((node) => node.key === edge.target)?.position ?? source;
  const at = { x: source.x + STEP_X, y: target.y };
  const missing = at.x + STEP_X - target.x;
  const shift = new Map<string, number>();
  if (missing > 0) for (const key of downstreamOf(graph, edge.target)) shift.set(key, missing);
  return { at, shift };
}
