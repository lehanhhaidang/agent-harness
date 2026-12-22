import {
  type Graph,
  type GraphEdge,
  type GraphNode,
  handlesOf,
  inputsOf,
  isContainer,
} from "./graph";
import { blockSize, cardSize, INSIDE } from "./node-size";

const GRID = 20;
const OPTIONS = {
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.layered.spacing.nodeNodeBetweenLayers": "120",
  "elk.spacing.nodeNode": "40",
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
};

type Place = { x: number; y: number; size?: { width: number; height: number } };

/**
 * A left-to-right position for every step, branches in the order of their ports. Start keeps its place, so the graph
 * does not jump away. Steps inside a container are placed first, and the container takes the size they need. The
 * layout library loads the first time this runs.
 */
export async function arrange(graph: Graph): Promise<Map<string, Place>> {
  const places = new Map<string, Place>();
  const outer: GraphNode[] = [];
  for (const node of graph.nodes) {
    if (node.parent) continue;
    const inside = graph.nodes.filter((step) => step.parent === node.key);
    if (!isContainer(node) || !inside.length) {
      outer.push(node);
      continue;
    }
    const steps = await layered(inside, graph.edges);
    const size = { width: 0, height: 0 };
    for (const step of inside) {
      const at = steps.get(step.key) ?? { x: 0, y: 0 };
      const place = { x: at.x + INSIDE.left, y: at.y + INSIDE.top };
      const block = blockSize(step);
      size.width = Math.max(size.width, place.x + block.width + INSIDE.right);
      size.height = Math.max(size.height, place.y + block.height + INSIDE.bottom);
      places.set(step.key, place);
    }
    places.set(node.key, { x: 0, y: 0, size });
    outer.push({ ...node, size });
  }
  const placed = await layered(outer, graph.edges);
  const anchor = outer.find((node) => node.type === "start") ?? outer[0];
  const from = anchor && placed.get(anchor.key);
  if (!anchor || !from) return new Map();
  for (const [key, { x, y }] of placed)
    places.set(key, {
      ...places.get(key),
      x: anchor.position.x + x - from.x,
      y: anchor.position.y + y - from.y,
    });
  return places;
}

/** Positions on the grid for steps that share one canvas, the leftmost and topmost at 0. */
async function layered(
  nodes: GraphNode[],
  edges: GraphEdge[],
): Promise<Map<string, { x: number; y: number }>> {
  const { default: ELK } = await import("elkjs/lib/elk.bundled.js");
  const portId = (key: string, side: "in" | "out", port: string) => `${key}|${side}|${port}`;
  const result = await new ELK().layout({
    id: "graph",
    layoutOptions: OPTIONS,
    children: nodes.map((node) => {
      const { width, height } = cardSize(node);
      const block = blockSize(node);
      const portsOn = (side: "in" | "out", ports: string[]) =>
        ports.map((port, index) => ({
          id: portId(node.key, side, port),
          x: side === "in" ? 0 : width,
          y: ((index + 1) / (ports.length + 1)) * height,
        }));
      return {
        id: node.key,
        width,
        height: block.height,
        layoutOptions: { "elk.portConstraints": "FIXED_POS" },
        ports: [...portsOn("in", inputsOf(node)), ...portsOn("out", handlesOf(node))],
      };
    }),
    // A connection from a port the step no longer has cannot be laid out; the Checklist reports it.
    edges: edges.flatMap((edge, index) => {
      const source = nodes.find((node) => node.key === edge.source);
      const target = nodes.find((node) => node.key === edge.target);
      const input = edge.target_port ?? "in";
      if (!source || !handlesOf(source).includes(edge.handle)) return [];
      if (!target || !inputsOf(target).includes(input)) return [];
      return [
        {
          id: String(index),
          sources: [portId(source.key, "out", edge.handle)],
          targets: [portId(target.key, "in", input)],
        },
      ];
    }),
  });
  const snap = (value: number) => Math.round(value / GRID) * GRID;
  const placed = result.children ?? [];
  const left = Math.min(...placed.map(({ x = 0 }) => x));
  const top = Math.min(...placed.map(({ y = 0 }) => y));
  return new Map(
    placed.map(({ id, x = 0, y = 0 }) => [id, { x: snap(x - left), y: snap(y - top) }]),
  );
}
