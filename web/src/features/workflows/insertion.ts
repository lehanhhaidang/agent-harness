import { handlesOf, inputsOf, type Graph, type GraphNode, type GraphEdge } from "./graph";

export type Insertion = {
  before: Graph;
  after: Graph;
  redirect?: Graph;
  target?: string;
  source?: string;
};

/** Preserve the original binding unless the user explicitly switches to the new output. */
export function insertStep(graph: Graph, edge: GraphEdge, node: GraphNode): Insertion | null {
  const target = graph.nodes.find((item) => item.key === edge.target);
  const inputs = inputsOf(node);
  if (
    !target ||
    !graph.edges.includes(edge) ||
    inputs.length !== 1 ||
    !handlesOf(node).includes("out")
  )
    return null;
  const incoming: GraphEdge = { source: edge.source, handle: edge.handle, target: node.key };
  if (inputs[0] !== "in") incoming.target_port = inputs[0];
  const outgoing = { ...edge, source: node.key, handle: "out" };
  const after = {
    ...graph,
    nodes: [...graph.nodes, { ...node, definition: undefined }],
    edges: graph.edges.flatMap((e) => (e === edge ? [incoming, outgoing] : [e])),
  };
  const binding = target.settings.source as
    | { node_key?: string; port?: string; path?: unknown[] }
    | undefined;
  if (!binding || binding.node_key !== edge.source || binding.port !== edge.handle)
    return { before: graph, after };
  const result: Insertion = { before: graph, after, target: target.key, source: edge.source };
  const fields = node.definition?.collection_fields ?? [];
  if (fields.length === 1) {
    const source = { node_key: node.key, port: "out", path: [fields[0]] };
    result.redirect = {
      ...after,
      nodes: after.nodes.map((n) =>
        n === target ? { ...target, settings: { ...target.settings, source } } : n,
      ),
    };
  }
  return result;
}
