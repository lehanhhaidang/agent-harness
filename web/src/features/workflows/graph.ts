import { TRANSFORM_DEFAULTS, structuredPaths } from "./transform-config";
import { resourceDefaults } from "./resource-config";
import { controlDefaults, switchHandles } from "./control-config";
import { serviceDefaults } from "./service-config";
import type { NodeType, WorkflowResponse } from "@/shared/api";
import type { Connection, Edge, Node } from "@xyflow/react";

/** A node as the API stores it (spec P4-05, item 2). */
export type GraphNode = {
  key: string;
  version?: number;
  definition?: WorkflowResponse["catalog"][number];
  type: NodeKind;
  title: string;
  position: { x: number; y: number };
  settings: Record<string, unknown>;
  /** Passes its input on without running. */
  disabled?: boolean;
  /** The container the step sits in; `position` is relative to it. */
  parent?: string | null;
  size?: { width: number; height: number } | null;
};

export type GraphNote = {
  x: number;
  y: number;
  text: string;
  color?: string;
  width?: number;
  height?: number;
};

export type GraphEdge = { source: string; handle: string; target: string; target_port?: string };
export type Graph = {
  notes?: GraphNote[];
  version?: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
};

export type NodeKind = NodeType;

export type Handle = string;

export function withCatalog(graph: Graph, catalog: WorkflowResponse["catalog"]): Graph {
  return {
    ...graph,
    nodes: graph.nodes.map((node) => ({
      ...node,
      definition: catalog.find((def) => def.type === node.type && def.version === node.version),
    })),
  };
}

/** Steps a container cannot hold: a run's ends, and other containers. */
const NOT_INSIDE: ReadonlySet<NodeKind> = new Set(["start", "end", "for_each", "loop"]);

export function fitsInside(kind: NodeKind) {
  return !NOT_INSIDE.has(kind);
}

/** The first version of each repeating step that holds other steps; before it, one step sat in the settings. */
export const CONTAINERS: Partial<Record<NodeKind, number>> = { for_each: 2, loop: 2 };

/** Whether other steps can sit inside this one. */
export function isContainer(node: GraphNode | undefined): boolean {
  const since = node && CONTAINERS[node.type];
  return since !== undefined && (node?.version ?? 1) >= since;
}

/** The step as it is saved: the catalog definition is only for this page. */
export function withoutDefinition(node: GraphNode): GraphNode {
  const saved = { ...node };
  delete saved.definition;
  return saved;
}

export function palette(catalog: WorkflowResponse["catalog"]) {
  const groups = new Map<string, NodeKind[]>();
  for (const def of catalog) {
    if (def.type === "start") continue;
    const kinds = groups.get(def.group) ?? [];
    if (!kinds.includes(def.type)) kinds.push(def.type);
    groups.set(def.group, kinds);
  }
  return Array.from(groups, ([group, kinds]) => ({ group, kinds }));
}

/** Steps with an error branch, and whether they also have retries. A shared test keeps it equal to the API's. */
export const CAN_FAIL: Partial<Record<NodeKind, boolean>> = {
  code: true,
  execute_workflow: false,
  http_request: true,
  rss_feed_read: true,
  extract_from_file: true,
  convert_to_file: true,
  compression: true,
  data_table: true,
  agent: true,
  llm: true,
  tool: true,
  knowledge: true,
  send: false,
  reply: false,
  coingecko: true,
  quickchart: true,
  notion: true,
  x: true,
  google_sheets: true,
  gmail: true,
};

export const STARTER_SETTINGS: Record<NodeKind, Record<string, unknown>> = {
  ...TRANSFORM_DEFAULTS,
  ...resourceDefaults,
  ...controlDefaults,
  ...serviceDefaults,
  filter: {
    source: { node_key: "", port: "out", path: [] },
    match: "all",
    rules: [{ kind: "number", path: [], operator: "ge", value: 0 }],
  },
  start: {},
  agent: { mode: "use", message: "" },
  llm: { message: "", instructions: "", json: false },
  tool: { tool: "", arguments: {}, mode: "allow" },
  knowledge: { knowledge_base_ids: [], query: "", top_k: 5 },
  condition: { match: "all", rules: [{ left: "", operator: "equals", right: "" }] },
  for_each: { list: "", on_failure: "stop" },
  loop: {
    until: { match: "all", rules: [{ left: "", operator: "equals", right: "" }] },
    wait_seconds: 30,
    max_rounds: 10,
    on_limit: "fail",
  },
  ask: { kind: "approval", message: "", wait_hours: 24 },
  template: { text: "" },
  send: { connection_id: "", chat: "", message: "", format: "markdown" },
  reply: { message: "", format: "markdown" },
  end: { outputs: [] },
};

/** Family members share a form and validation logic. Keep their keys tied to the defaults. */
export function familyMap<T extends object, V>(defaults: T, make: (kind: string) => V) {
  type Members = { [K in keyof T as string extends K ? never : K]: V };
  return Object.fromEntries(Object.keys(defaults).map((kind) => [kind, make(kind)])) as Members;
}

/** Historical run snapshots have no catalog. Keep their original port layout as a fallback. */
export function inputsOf(node: GraphNode): string[] {
  if (node.definition?.input_ports) return node.definition.input_ports;
  if (node.type === "start") return [];
  return node.type === "merge" || node.type === "compare_datasets" ? ["a", "b"] : ["in"];
}

/** A node's output handles: one per branch, plus `error` when it follows its error branch. */
export function handlesOf(node: GraphNode): Handle[] {
  if (node.type === "switch") return switchHandles(node.settings);
  if (node.type === "ask")
    return node.settings.kind === "approval" ? ["approved", "rejected"] : ["out"];
  if (node.definition?.output_ports)
    return node.definition.output_ports.filter(
      (port) => port !== "error" || node.settings.on_error === "branch",
    );
  if (node.type === "compare_datasets") return ["only_a", "same", "different", "only_b"];
  if (node.type === "end" || node.type === "stop_error") return [];
  let base: Handle[] = ["out"];
  if (node.type === "condition") base = ["true", "false"];

  if (canFail(node) && node.settings.on_error === "branch") base = [...base, "error"];
  return base;
}

export function canFail(node: GraphNode) {
  return node.type in CAN_FAIL || isContainer(node);
}

export function canRetry(node: GraphNode) {
  return CAN_FAIL[node.type] === true;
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
export type NoteNode = Node<{ text: string; color?: string }, "note">;
export type CanvasNode = FlowNode | NoteNode;

/** The part of a note it is dragged by; the rest is text to edit. */
export const NOTE_GRIP_CLASS = "note-grip";

/** Used until the admin resizes a note. */
const NOTE_SIZE = { width: 224, height: 144 };

/** Notes as canvas nodes. A step's key never holds ":", so the ids cannot clash. */
export function toNoteNodes(notes: GraphNote[], from = 0): NoteNode[] {
  return notes.map(({ x, y, text, color, width, height }, index) => ({
    id: `note:${from + index}`,
    type: "note",
    position: { x, y },
    data: { text, color },
    // Only a size the admin chose is saved; `style` is where the default lives.
    style: NOTE_SIZE,
    width,
    height,
    dragHandle: `.${NOTE_GRIP_CLASS}`,
    zIndex: -1,
  }));
}

export function fromNoteNodes(notes: NoteNode[]): GraphNote[] {
  return notes.map(({ position, data, width, height }) => ({
    x: Math.round(position.x),
    y: Math.round(position.y),
    text: data.text,
    ...(data.color ? { color: data.color } : {}),
    ...(width && height ? { width: Math.round(width), height: Math.round(height) } : {}),
  }));
}

export function toFlow(graph: Graph): { nodes: FlowNode[]; edges: Edge[] } {
  // The canvas needs a container before the steps inside it.
  const nodes = graph.nodes.toSorted(
    (a, b) => Number(Boolean(a.parent)) - Number(Boolean(b.parent)),
  );
  return {
    nodes: nodes.map(toFlowNode),
    edges: graph.edges.map(toFlowEdge),
  };
}

/** Used until the admin resizes a container or its steps need more room. */
export const CONTAINER_SIZE = { width: 480, height: 280 };

function toFlowNode(node: GraphNode): FlowNode {
  return {
    id: node.key,
    type: "step",
    position: node.position,
    data: { node },
    ...(isContainer(node) ? (node.size ?? CONTAINER_SIZE) : {}),
    ...(node.parent ? { parentId: node.parent } : {}),
  };
}

/** Only a size that is not the default is saved. */
function sizeOf({ width, height, data: { node } }: FlowNode): Pick<GraphNode, "size"> {
  if (!isContainer(node) || !width || !height) return {};
  const size = { width: Math.round(width), height: Math.round(height) };
  const standard = size.width === CONTAINER_SIZE.width && size.height === CONTAINER_SIZE.height;
  return node.size || !standard ? { size } : {};
}

export function fromFlow(nodes: FlowNode[], edges: Edge[]): Graph {
  return {
    version: 1,
    nodes: nodes.map((item) => ({
      ...item.data.node,
      position: { x: Math.round(item.position.x), y: Math.round(item.position.y) },
      ...sizeOf(item),
    })),
    edges: edges.map((edge) => ({
      source: edge.source,
      handle: edge.sourceHandle ?? "out",
      target: edge.target,
      ...(edge.targetHandle && edge.targetHandle !== "in"
        ? { target_port: edge.targetHandle }
        : {}),
    })),
  };
}

export function toFlowEdge(edge: GraphEdge): Edge {
  return {
    id: edgeId(edge),
    type: "flow",
    source: edge.source,
    sourceHandle: edge.handle,
    target: edge.target,
    targetHandle: edge.target_port ?? "in",
  };
}

/** The edge drawn between two handles; its id matches the one the saved graph gives it. */
export function connectionEdge(connection: Connection): Edge {
  return toFlowEdge({
    source: connection.source,
    handle: connection.sourceHandle ?? "out",
    target: connection.target,
    target_port: connection.targetHandle ?? "in",
  });
}

export function edgeId(edge: GraphEdge) {
  return `${edge.source}:${edge.handle}->${edge.target}:${edge.target_port ?? "in"}`;
}

/** Keys of every step before `key`. A step inside a container also comes after everything before that container. */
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
  const parent = graph.nodes.find((node) => node.key === key)?.parent;
  const container = graph.nodes.find((node) => node.key === parent);
  if (container && container.key !== key && !container.parent)
    for (const before of upstreamOf(graph, container.key)) seen.add(before);
  return seen;
}

/** The names a container gives the steps inside it. */
export function loopNames(container: GraphNode | undefined): string[] {
  if (container?.type === "for_each") return ["item", "index"];
  return container?.type === "loop" ? ["round"] : [];
}

/** The variables a node may read: each upstream node's outputs, and the Start node's input fields. */
export function variablesFor(graph: Graph, key: string): string[] {
  const parent = graph.nodes.find((node) => node.key === key)?.parent;
  const container = graph.nodes.find((node) => node.key === parent);
  return [...loopNames(container), ...variablesOf(graph, upstreamOf(graph, key))];
}

/** What a container's own settings may read once its steps ran: those steps, and the item or round. */
export function variablesInside(graph: Graph, container: GraphNode): string[] {
  const inside = graph.nodes.filter((node) => node.parent === container.key);
  return [...loopNames(container), ...variablesOf(graph, new Set(inside.map((node) => node.key)))];
}

/** What a chat message carries; the API's `NO_MESSAGE` has every field. */
const MESSAGE_FIELDS = [
  "text",
  "command",
  "args",
  "history",
  "sender.id",
  "sender.name",
  "sender.username",
  "channel",
  "conversation_id",
  "message_id",
];

function variablesOf(graph: Graph, before: ReadonlySet<string>): string[] {
  const names: string[] = [];
  for (const node of graph.nodes) {
    if (!before.has(node.key)) continue;
    for (const field of node.definition?.outputs ?? []) names.push(`${node.key}.${field}`);
    if (node.type === "agent" || node.type === "llm")
      for (const path of structuredPaths(node.settings)) names.push(node.key + "." + path);
    if (node.type === "start") {
      const properties = (
        node.settings.inputs as { properties?: Record<string, unknown> } | undefined
      )?.properties;
      for (const name of Object.keys(properties ?? {})) names.push(`${node.key}.inputs.${name}`);
      if (node.settings.chat)
        for (const path of MESSAGE_FIELDS) names.push(`${node.key}.message.${path}`);
    }
    if (canFail(node) && node.settings.on_error === "branch") {
      names.push(`${node.key}.error.code`, `${node.key}.error.message`);
    }
  }
  return names;
}
