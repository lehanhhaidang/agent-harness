import type { Graph } from "./graph";

function normalized(value: unknown) {
  return JSON.stringify(value, (_, part) =>
    part && typeof part === "object" && !Array.isArray(part)
      ? Object.fromEntries(Object.entries(part).sort(([a], [b]) => a.localeCompare(b)))
      : part,
  );
}

/** Layout and labels do not affect outputs. A changed input invalidates downstream results. */
export function outdated(graph: Graph, snapshot?: Graph) {
  const stale = new Set<string>();
  if (!snapshot) return stale;
  const previous = new Map(snapshot.nodes.map((node) => [node.key, node]));
  const incoming = (g: Graph, key: string) =>
    g.edges.filter((e) => e.target === key).map((e) => [e.source, e.handle, e.target_port ?? "in"]);
  for (const node of graph.nodes) {
    const old = previous.get(node.key);
    if (
      !old ||
      node.type !== old.type ||
      node.version !== old.version ||
      normalized(node.settings) !== normalized(old.settings) ||
      normalized(incoming(graph, node.key)) !== normalized(incoming(snapshot, node.key))
    )
      stale.add(node.key);
  }
  for (const key of stale)
    for (const edge of graph.edges) if (edge.source === key) stale.add(edge.target);
  return stale;
}
