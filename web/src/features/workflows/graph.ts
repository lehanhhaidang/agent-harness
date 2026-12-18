import type { Edge, Node } from "@xyflow/react";

/** A node as the API stores it (spec P4-05, item 2). */
export type GraphNode = {
  key: string;
  type: NodeKind;
  title: string;
  position: { x: number; y: number };
  settings: Record<string, unknown>;
};

export type GraphEdge = { source: string; handle: string; target: string };
export type Graph = { nodes: GraphNode[]; edges: GraphEdge[] };

export const NODE_KINDS = [
  "start",
  "agent",
  "llm",
  "tool",
  "knowledge",
  "condition",
  "for_each",
  "loop",
  "ask",
  "template",
  "send",
  "end",
] as const;
export type NodeKind = (typeof NODE_KINDS)[number];

/** The palette's groups, in order (spec P4-06, item 2). */
export type PaletteGroup = "ai" | "tools" | "flow" | "people" | "channels" | "data";
export type Handle = "out" | "true" | "false" | "approved" | "rejected" | "error";

export const PALETTE: { group: PaletteGroup; kinds: NodeKind[] }[] = [
  { group: "ai", kinds: ["agent", "llm"] },
  { group: "tools", kinds: ["tool", "knowledge"] },
  { group: "flow", kinds: ["condition", "for_each", "loop"] },
  { group: "people", kinds: ["ask"] },
  { group: "channels", kinds: ["send"] },
  { group: "data", kinds: ["template", "end"] },
];

/** What each node type outputs, read later as `{{key.field}}`. Mirrors the API's checks. */
export const OUTPUTS: Record<NodeKind, string[]> = {
  start: ["inputs", "time", "trigger", "body"],
  agent: ["answer", "sources"],
  llm: ["text", "json"],
  tool: ["text", "json"],
  knowledge: ["passages", "text"],
  condition: [],
  for_each: ["results"],
  loop: ["result", "rounds"],
  ask: ["decision", "answer", "answered_by"],
  template: ["text"],
  send: ["message_ids", "chat"],
  end: [],
};

export const CAN_FAIL: readonly NodeKind[] = ["agent", "llm", "tool"];

export const STARTER_SETTINGS: Record<NodeKind, Record<string, unknown>> = {
  start: {},
  agent: { mode: "use", message: "" },
  llm: { message: "", instructions: "", json: false },
  tool: { tool: "", arguments: {}, mode: "allow" },
  knowledge: { knowledge_base_ids: [], query: "", top_k: 5 },
  condition: { match: "all", rules: [{ left: "", operator: "equals", right: "" }] },
  for_each: { list: "", on_failure: "stop", step: { type: "llm", settings: { message: "" } } },
  loop: {
    step: { type: "tool", settings: { tool: "", arguments: {}, mode: "allow" } },
    until: { match: "all", rules: [{ left: "", operator: "equals", right: "" }] },
    wait_seconds: 30,
    max_rounds: 10,
    on_limit: "fail",
  },
  ask: { kind: "approval", message: "", wait_hours: 24 },
  template: { text: "" },
  send: { connection_id: "", chat: "", message: "", format: "markdown" },
  end: { outputs: [] },
};

/** A node's output handles: one per branch, plus `error` when it follows its error branch. */
export function handlesOf(node: GraphNode): Handle[] {
  if (node.type === "end") return [];
  let base: Handle[] = ["out"];
  if (node.type === "condition") base = ["true", "false"];
  if (node.type === "ask" && node.settings.kind === "approval") base = ["approved", "rejected"];
  if (CAN_FAIL.includes(node.type) && node.settings.on_error === "branch")
    base = [...base, "error"];
  return base;
}

export function canFail(kind: NodeKind) {
  return CAN_FAIL.includes(kind);
}

/** A key not used yet, from the node type: `llm`, `llm_2`, ... */
export function newKey(kind: NodeKind, taken: Iterable<string>): string {
  const used = new Set(taken);
  if (!used.has(kind)) return kind;
  for (let n = 2; ; n += 1) {
    if (!used.has(`${kind}_${n}`)) return `${kind}_${n}`;
  }
}

export type FlowNode = Node<{ node: GraphNode }, "step">;

export function toFlow(graph: Graph): { nodes: FlowNode[]; edges: Edge[] } {
  return {
    nodes: graph.nodes.map((node) => ({
      id: node.key,
      type: "step",
      position: node.position,
      data: { node },
      deletable: node.type !== "start",
    })),
    edges: graph.edges.map((edge) => ({
      id: edgeId(edge),
      source: edge.source,
      sourceHandle: edge.handle,
      target: edge.target,
    })),
  };
}

export function fromFlow(nodes: FlowNode[], edges: Edge[]): Graph {
  return {
    nodes: nodes.map((item) => ({
      ...item.data.node,
      position: { x: Math.round(item.position.x), y: Math.round(item.position.y) },
    })),
    edges: edges.map((edge) => ({
      source: edge.source,
      handle: edge.sourceHandle ?? "out",
      target: edge.target,
    })),
  };
}

export function edgeId(edge: GraphEdge) {
  return `${edge.source}:${edge.handle}->${edge.target}`;
}

/** Keys of every node with a path to `key`. */
export function upstreamOf(graph: Graph, key: string): Set<string> {
  const seen = new Set<string>();
  const queue = [key];
  while (queue.length) {
    const current = queue.shift();
    for (const edge of graph.edges) {
      if (edge.target === current && !seen.has(edge.source)) {
        seen.add(edge.source);
        queue.push(edge.source);
      }
    }
  }
  seen.delete(key);
  return seen;
}

/** The variables a node may read: each upstream node's outputs, and the Start node's input fields. */
export function variablesFor(graph: Graph, key: string, inLoop = false): string[] {
  const before = upstreamOf(graph, key);
  const names: string[] = inLoop ? ["item", "index"] : [];
  for (const node of graph.nodes) {
    if (!before.has(node.key)) continue;
    for (const field of OUTPUTS[node.type]) names.push(`${node.key}.${field}`);
    if (node.type === "start") {
      const properties = (
        node.settings.inputs as { properties?: Record<string, unknown> } | undefined
      )?.properties;
      for (const name of Object.keys(properties ?? {})) names.push(`${node.key}.inputs.${name}`);
    }
    if (canFail(node.type) && node.settings.on_error === "branch") {
      names.push(`${node.key}.error.code`, `${node.key}.error.message`);
    }
  }
  return names;
}
