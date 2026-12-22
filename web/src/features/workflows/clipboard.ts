import type { WorkflowResponse } from "@/shared/api";

import { type Graph, type GraphEdge, type GraphNode, newKey, withoutDefinition } from "./graph";
import { withInside } from "./containers";
import { blockSize } from "./node-size";
import { groupSpot, siblings } from "./placement";

const KIND = "agent-harness/nodes";
const VERSION = 1;

export type Clip = { nodes: GraphNode[]; edges: GraphEdge[] };

/** The chosen steps, what is inside the containers among them, and the connections between them, as clipboard text. Null when only Start is chosen. */
export function copySteps(graph: Graph, keys: ReadonlySet<string>): string | null {
  const all = withInside(graph.nodes, keys);
  const nodes = graph.nodes
    .filter((node) => all.has(node.key) && node.type !== "start")
    .map(withoutDefinition);
  if (!nodes.length) return null;
  const copied = new Set(nodes.map((node) => node.key));
  const edges = graph.edges.filter((edge) => copied.has(edge.source) && copied.has(edge.target));
  return JSON.stringify({ kind: KIND, version: VERSION, nodes, edges });
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The steps in some clipboard text, or null when it holds anything else or steps this server does not know. */
export function readClip(text: string, catalog: WorkflowResponse["catalog"]): Clip | null {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return null;
  }
  if (!isRecord(raw) || raw.kind !== KIND || raw.version !== VERSION) return null;
  if (!Array.isArray(raw.nodes) || !Array.isArray(raw.edges)) return null;
  const known = (node: unknown) =>
    isRecord(node) &&
    typeof node.key === "string" &&
    typeof node.title === "string" &&
    node.type !== "start" &&
    isRecord(node.settings) &&
    isRecord(node.position) &&
    (node.parent === undefined || node.parent === null || typeof node.parent === "string") &&
    Number.isFinite(node.position.x) &&
    Number.isFinite(node.position.y) &&
    catalog.some((def) => def.type === node.type && def.version === node.version);
  const connected = (edge: unknown) =>
    isRecord(edge) &&
    [edge.source, edge.handle, edge.target].every((part) => typeof part === "string") &&
    (edge.target_port === undefined || typeof edge.target_port === "string");
  if (!raw.nodes.length || !raw.nodes.every(known) || !raw.edges.every(connected)) return null;
  return { nodes: raw.nodes as GraphNode[], edges: raw.edges as GraphEdge[] };
}

/** Points `{{old.field}}` and bindings at the pasted copies; references to other steps stay as they are. */
function rewire(value: unknown, keys: ReadonlyMap<string, string>): unknown {
  if (typeof value === "string")
    return value.replace(
      /(\{\{\s*)([^\s.{}]+)(?=\s*[.}])/g,
      (_, open: string, key: string) => open + (keys.get(key) ?? key),
    );
  if (Array.isArray(value)) return value.map((item) => rewire(item, keys));
  if (!isRecord(value)) return value;
  return Object.fromEntries(
    Object.entries(value).map(([name, item]) => [
      name,
      name === "node_key" && typeof item === "string"
        ? (keys.get(item) ?? item)
        : rewire(item, keys),
    ]),
  );
}

/**
 * Copies of the steps with new keys, their top-left corner at `at` or the first free place below it. Steps copied
 * without their container go into `parent`, or onto the canvas.
 */
export function pasteSteps(
  graph: Graph,
  clip: Clip,
  at: { x: number; y: number },
  parent?: string | null,
): Clip {
  const taken = new Set(graph.nodes.map((node) => node.key));
  const keys = new Map<string, string>();
  for (const node of clip.nodes) {
    const key = newKey(node.type, taken);
    taken.add(key);
    keys.set(node.key, key);
  }
  const within = (node: GraphNode) => Boolean(node.parent && keys.has(node.parent));
  const roots = clip.nodes.filter((node) => !within(node));
  const left = Math.min(...roots.map((node) => node.position.x));
  const top = Math.min(...roots.map((node) => node.position.y));
  const moved = ({ position: { x, y } }: GraphNode) => ({
    x: Math.round(x - left + at.x),
    y: Math.round(y - top + at.y),
  });
  const down = groupSpot(
    siblings(graph, parent),
    roots.map((node) => ({ position: moved(node), ...blockSize(node) })),
  );
  /** A copied step stays with its container's copy; any other goes to `parent`. */
  const placed = (node: GraphNode): Partial<GraphNode> => {
    if (within(node)) return { parent: keys.get(node.parent ?? ""), position: node.position };
    const { x, y } = moved(node);
    return { parent: parent ?? undefined, position: { x, y: y + down } };
  };
  return {
    nodes: clip.nodes.map((node) => ({
      ...node,
      ...placed(node),
      key: keys.get(node.key) ?? node.key,
      settings: rewire(node.settings, keys) as GraphNode["settings"],
    })),
    edges: clip.edges.flatMap((edge) => {
      const source = keys.get(edge.source);
      const target = keys.get(edge.target);
      return source && target ? [{ ...edge, source, target }] : [];
    }),
  };
}
