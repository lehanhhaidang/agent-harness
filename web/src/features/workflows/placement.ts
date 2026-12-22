import { type Graph, type GraphEdge, type GraphNode, handlesOf, isContainer } from "./graph";
import { blockSize, CARD_LABEL_HEIGHT, CARD_SIZE, cardSize, STEP_X, STEP_Y } from "./node-size";

type XY = { x: number; y: number };

/** `key` and every step after it. */
export function downstreamOf(graph: Graph, key: string): Set<string> {
  const seen = new Set([key]);
  for (const current of seen)
    for (const edge of graph.edges) if (edge.source === current) seen.add(edge.target);
  return seen;
}

/** The free distance between two connected steps. */
const GAP = STEP_X - CARD_SIZE;
const CARD_BLOCK = { width: CARD_SIZE, height: CARD_SIZE + CARD_LABEL_HEIGHT };

/** How far down a group of steps has to move so none of them covers a step already there. */
export function groupSpot(
  nodes: GraphNode[],
  group: { position: XY; width: number; height: number }[],
): number {
  let down = 0;
  const covered = () =>
    group.some(({ position: { x, y }, width, height }) =>
      nodes.some((node) => {
        const taken = blockSize(node);
        return (
          node.position.x < x + width &&
          x < node.position.x + taken.width &&
          y + down < node.position.y + taken.height &&
          node.position.y < y + down + height
        );
      }),
    );
  while (covered()) down += STEP_Y;
  return down;
}

/** `at`, or the first place below it where a step of this size does not cover another one. */
export function freeSpot(nodes: GraphNode[], at: XY, size = CARD_BLOCK): XY {
  return { x: at.x, y: at.y + groupSpot(nodes, [{ position: at, ...size }]) };
}

/** The steps that share a canvas with `node`: those in the same container, or those in none. */
export function siblings(graph: Graph, parent: string | null | undefined): GraphNode[] {
  return graph.nodes.filter((node) => (node.parent ?? null) === (parent ?? null));
}

/** Where the step after an output goes: one step to the right, branches spread around their source. */
export function spotAfter(graph: Graph, source: GraphNode, port: string): XY {
  const ports = handlesOf(source);
  const offset = Math.max(0, ports.indexOf(port)) - (ports.length - 1) / 2;
  const { width, height } = cardSize(source);
  const middle = isContainer(source) ? (height - CARD_SIZE) / 2 : 0;
  return freeSpot(siblings(graph, source.parent), {
    x: source.position.x + width + GAP,
    y: source.position.y + middle + offset * STEP_Y,
  });
}

/**
 * Where a step this wide goes when inserted into `edge`, and how far the steps after it move right to make room.
 * Steps already far enough apart stay where they are.
 */
export function roomInside(
  graph: Graph,
  edge: GraphEdge,
  width = CARD_SIZE,
): { at: XY; shift: Map<string, number> } {
  const source = graph.nodes.find((node) => node.key === edge.source);
  const target = graph.nodes.find((node) => node.key === edge.target);
  const from = source?.position ?? { x: 0, y: 0 };
  const to = target?.position ?? from;
  const middle = target && isContainer(target) ? (cardSize(target).height - CARD_SIZE) / 2 : 0;
  const at = { x: from.x + (source ? cardSize(source).width : CARD_SIZE) + GAP, y: to.y + middle };
  const missing = at.x + width + GAP - to.x;
  const shift = new Map<string, number>();
  if (missing > 0) for (const key of downstreamOf(graph, edge.target)) shift.set(key, missing);
  return { at, shift };
}
