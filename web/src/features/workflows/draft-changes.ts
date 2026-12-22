import { edgeId, type Graph, type GraphNode } from "./graph";

/** One value that differs. `path` starts at a node field (`title`, `disabled`, `parent`) or a setting's name. */
export type ValueChange = { path: string[]; before: unknown; after: unknown };
export type StepChange = { node: GraphNode; values: ValueChange[] };

export type DraftChanges = {
  added: GraphNode[];
  removed: GraphNode[];
  changed: StepChange[];
  /** Connections made and cut between steps. */
  connected: Graph["edges"];
  disconnected: Graph["edges"];
  count: number;
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The same text for equal values: the server does not keep the order of an object's keys. */
function canonical(value: unknown): string {
  return (
    JSON.stringify(value, (_, item: unknown) =>
      isRecord(item)
        ? Object.fromEntries(Object.entries(item).toSorted(([a], [b]) => (a < b ? -1 : 1)))
        : item,
    ) ?? ""
  );
}

function valueChanges(before: unknown, after: unknown, path: string[]): ValueChange[] {
  if (canonical(before) === canonical(after)) return [];
  if (!isRecord(before) || !isRecord(after)) return [{ path, before, after }];
  const names = new Set([...Object.keys(before), ...Object.keys(after)]);
  return [...names].flatMap((name) => valueChanges(before[name], after[name], [...path, name]));
}

/** What decides how a step runs or reads. Its place and size on the canvas do not. */
function partsOf(node: GraphNode) {
  return {
    title: node.title,
    type: node.type,
    version: node.version,
    disabled: Boolean(node.disabled),
    parent: node.parent ?? undefined,
  };
}

/** What the draft changed since `published`. Positions, sizes and notes do not count. */
export function draftChanges(published: Graph, draft: Graph): DraftChanges {
  const before = new Map(published.nodes.map((node) => [node.key, node]));
  const after = new Set(draft.nodes.map((node) => node.key));
  const oldEdges = new Set(published.edges.map(edgeId));
  const newEdges = new Set(draft.edges.map(edgeId));

  const added = draft.nodes.filter((node) => !before.has(node.key));
  const removed = published.nodes.filter((node) => !after.has(node.key));
  const changed = draft.nodes.flatMap((node) => {
    const old = before.get(node.key);
    if (!old) return [];
    const values = [
      ...valueChanges(partsOf(old), partsOf(node), []),
      ...valueChanges(old.settings, node.settings, []),
    ];
    return values.length ? [{ node, values }] : [];
  });
  const connected = draft.edges.filter((edge) => !oldEdges.has(edgeId(edge)));
  const disconnected = published.edges.filter((edge) => !newEdges.has(edgeId(edge)));
  return {
    added,
    removed,
    changed,
    connected,
    disconnected,
    count: added.length + removed.length + changed.length + connected.length + disconnected.length,
  };
}
