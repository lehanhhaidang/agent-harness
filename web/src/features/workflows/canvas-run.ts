import type { WorkflowNodeStateResponse } from "@/shared/api";

import type { EdgeStatus, StepStatus } from "./canvas-context";
import { edgeId, type Graph } from "./graph";

function normalized(value: unknown) {
  return JSON.stringify(value, (_, part) =>
    part && typeof part === "object" && !Array.isArray(part)
      ? Object.fromEntries(Object.entries(part).sort(([a], [b]) => a.localeCompare(b)))
      : part,
  );
}

/** The part of a run a step inside a container belongs to, from its key `container:number:step`. */
export function passOf(key: string): { container: string; number: number } | null {
  const [container = "", number, step] = key.split(":");
  return step === undefined ? null : { container, number: Number(number) };
}

/** The step's key on the canvas, from its key in a run. */
const stepKey = (key: string) => key.slice(key.lastIndexOf(":") + 1);

type Steps = readonly WorkflowNodeStateResponse[] | undefined;

/** Every time a step ran: once per item or round inside a container, in that order. */
export function runsOf(steps: Steps, key: string): WorkflowNodeStateResponse[] {
  return (steps ?? [])
    .filter((step) => stepKey(step.key) === key)
    .toSorted((a, b) => (passOf(a.key)?.number ?? 0) - (passOf(b.key)?.number ?? 0));
}

/** Of a step's runs, the one that says most: the failed one, the one still going, or the last. */
export function mainRun(
  runs: readonly WorkflowNodeStateResponse[],
): WorkflowNodeStateResponse | undefined {
  return (
    runs.find((run) => run.status === "failed") ??
    runs.find((run) => run.status === "running" || run.status === "waiting") ??
    runs.at(-1)
  );
}

/** One state per step on the canvas, by the step's key there. */
export function stepResults(steps: Steps): Map<string, WorkflowNodeStateResponse> {
  const runs = new Map<string, WorkflowNodeStateResponse[]>();
  for (const step of steps ?? []) {
    const key = stepKey(step.key);
    const known = runs.get(key);
    if (known) known.push(step);
    else runs.set(key, [step]);
  }
  const results = new Map<string, WorkflowNodeStateResponse>();
  for (const [key, all] of runs) {
    const main = mainRun(all.length > 1 ? runsOf(all, key) : all);
    if (main) results.set(key, main);
  }
  return results;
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
  // A container's result comes from its steps, and theirs from what the container gave them.
  for (const key of stale) {
    for (const edge of graph.edges) if (edge.source === key) stale.add(edge.target);
    for (const node of graph.nodes) {
      if (node.key === key && node.parent) stale.add(node.parent);
      if (node.parent === key) stale.add(node.key);
    }
  }
  return stale;
}

/** What each step's card shows for a run. */
export function stepStatuses(
  graph: Graph,
  steps: Steps,
  marks: {
    stale?: ReadonlySet<string>;
    pinned?: ReadonlySet<string>;
    problem?: ReadonlySet<string>;
  },
): Map<string, StepStatus> {
  const results = stepResults(steps);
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
          state: result?.status,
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
  steps: Steps,
  stale?: ReadonlySet<string>,
): Map<string, EdgeStatus> {
  const results = stepResults(steps);
  const statuses = new Map<string, EdgeStatus>();
  for (const edge of graph.edges) {
    const result = results.get(edge.source);
    if (!result?.finished_at || stale?.has(edge.source)) continue;
    const taken = edge.handle in result.items || result.handle === edge.handle;
    let state: EdgeStatus["state"] = "skipped";
    if (taken && edge.handle === "error") state = "failed";
    else if (taken) state = results.get(edge.target)?.status === "running" ? "running" : "taken";
    const items = result.items[edge.handle];
    statuses.set(edgeId(edge), { state, items });
  }
  return statuses;
}
