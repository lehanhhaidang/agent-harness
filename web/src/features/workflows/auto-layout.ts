import { type Graph, handlesOf, inputsOf } from "./graph";
import { CARD_LABEL_HEIGHT, cardSize } from "./node-size";

const GRID = 20;
const OPTIONS = {
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.layered.spacing.nodeNodeBetweenLayers": "120",
  "elk.spacing.nodeNode": "40",
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
};

/**
 * A left-to-right position for every step, branches in the order of their ports. Start keeps its place, so the graph
 * does not jump away. The layout library loads the first time this runs.
 */
export async function arrange(graph: Graph): Promise<Map<string, { x: number; y: number }>> {
  const { default: ELK } = await import("elkjs/lib/elk.bundled.js");
  const portId = (key: string, side: "in" | "out", port: string) => `${key}|${side}|${port}`;
  const result = await new ELK().layout({
    id: "graph",
    layoutOptions: OPTIONS,
    children: graph.nodes.map((node) => {
      const { width, height } = cardSize(node);
      const portsOn = (side: "in" | "out", ports: string[]) =>
        ports.map((port, index) => ({
          id: portId(node.key, side, port),
          x: side === "in" ? 0 : width,
          y: ((index + 1) / (ports.length + 1)) * height,
        }));
      return {
        id: node.key,
        width,
        height: height + CARD_LABEL_HEIGHT,
        layoutOptions: { "elk.portConstraints": "FIXED_POS" },
        ports: [...portsOn("in", inputsOf(node)), ...portsOn("out", handlesOf(node))],
      };
    }),
    // A connection from a port the step no longer has cannot be laid out; the Checklist reports it.
    edges: graph.edges.flatMap((edge, index) => {
      const source = graph.nodes.find((node) => node.key === edge.source);
      const target = graph.nodes.find((node) => node.key === edge.target);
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
  const placed = new Map(result.children?.map(({ id, x = 0, y = 0 }) => [id, { x, y }]));
  const anchor = graph.nodes.find((node) => node.type === "start") ?? graph.nodes[0];
  const from = anchor && placed.get(anchor.key);
  if (!anchor || !from) return new Map();
  const snap = (value: number) => Math.round(value / GRID) * GRID;
  return new Map(
    Array.from(placed, ([key, { x, y }]) => [
      key,
      { x: anchor.position.x + snap(x - from.x), y: anchor.position.y + snap(y - from.y) },
    ]),
  );
}
