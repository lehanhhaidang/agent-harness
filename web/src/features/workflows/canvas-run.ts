import type { WorkflowRunResponse } from "@/shared/api";

import type { EdgeStatus, NodeState, StepStatus } from "./canvas-context";
import { edgeId, type Graph } from "./graph";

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
      Boolean(node.disabled) !== Boolean(old.disabled) ||
      normalized(node.settings) !== normalized(old.settings) ||
      normalized(incoming(graph, node.key)) !== normalized(incoming(snapshot, node.key))
    )
      stale.add(node.key);
  }
  for (const key of stale)
    for (const edge of graph.edges) if (edge.source === key) stale.add(edge.target);
  return stale;
}

/** What each step's card shows for a run. */
export function stepStatuses(
  graph: Graph,
  run: WorkflowRunResponse | undefined,
  marks: {
    stale?: ReadonlySet<string>;
    pinned?: ReadonlySet<string>;
    problem?: ReadonlySet<string>;
  },
): Map<string, StepStatus> {
  const results = new Map(run?.nodes.map((result) => [result.key, result]));
  return new Map(
    graph.nodes.map(({ key }) => {
      const result = results.get(key);
      const elapsedMs =
        result?.started_at && result.finished_at
          ? Math.max(0, Date.parse(result.finished_at) - Date.parse(result.started_at))
          : undefined;
      return [
        key,
        {
          state: result?.status as NodeState | undefined,
          stale: marks.stale?.has(key),
          pinned: marks.pinned?.has(key),
          problem: marks.problem?.has(key),
          elapsedMs,
        },
      ];
    }),
  );
}

/** What each edge carried in a run, by edge id. An edge out of a stale step shows nothing. */
export function edgeStatuses(
  graph: Graph,
  run: WorkflowRunResponse | undefined,
  stale?: ReadonlySet<string>,
): Map<string, EdgeStatus> {
  const results = new Map(run?.nodes.map((result) => [result.key, result]));
  const statuses = new Map<string, EdgeStatus>();
  for (const edge of graph.edges) {
    const result = results.get(edge.source);
    if (!result?.finished_at || stale?.has(edge.source)) continue;
    const output =
      result.ports[edge.handle] ?? (result.handle === edge.handle ? result.outputs : undefined);
    let state: EdgeStatus["state"] = "skipped";
    if (output && edge.handle === "error") state = "failed";
    else if (output) state = results.get(edge.target)?.status === "running" ? "running" : "taken";
    const items = Array.isArray(output?.items) ? output.items.length : undefined;
    statuses.set(edgeId(edge), { state, items });
  }
  return statuses;
}
