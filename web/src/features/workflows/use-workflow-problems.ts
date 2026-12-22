"use client";

import { useCallback, useMemo, useState } from "react";

import { checkGraph, type Problem } from "./checks";
import type { Graph } from "./graph";
import type { ServerCheck } from "./use-autosave";

/** Problems about how steps connect rather than about one setting. */
export const STRUCTURE_CODES = new Set([
  "unknown_handle",
  "invalid_target_port",
  "pair_input_required",
  "invalid_edge",
  "duplicate_edge",
  "unknown_node",
  "unreachable",
  "one_start_needed",
  "cycle",
  "cannot_disable",
  "unknown_container",
  "container_depth",
  "container_empty",
  "container_entry",
  "edge_crosses_container",
]);

const id = (problem: Problem) => `${problem.code}|${problem.node ?? ""}|${problem.setting ?? ""}`;
const fieldKey = (node: string, setting: string) => `${node}\u0000${setting}`;

/** The value a problem is about, read from `graph`; a nested setting (`step.message`) reads its top setting. */
function valueOf(graph: Graph, problem: Problem): string {
  const node = graph.nodes.find((item) => item.key === problem.node);
  const name = problem.setting?.split(".")[0];
  return JSON.stringify(name && node ? node.settings[name] : null);
}

/**
 * Every problem that blocks publishing, and when each shows (spec P4-06, item 4).
 *
 * Problems are found in the browser as the graph changes ("reward early": a fixed setting clears at once). The
 * API's own findings are added only for what the canvas cannot check, and only while the setting they are about
 * is unchanged. A setting's problem shows once the admin left its field, and every problem of the steps there were
 * when they tried to publish ("punish late": a step just added is not marked before anyone filled it in).
 */
export function useWorkflowProblems(graph: Graph, server: ServerCheck | null) {
  /** The steps there were when the admin last tried to publish; steps added later start unmarked again. */
  const [attempted, setAttempted] = useState<ReadonlySet<string> | null>(null);
  const [left, setLeft] = useState<ReadonlySet<string>>(new Set());
  const all = useMemo(() => {
    const found = checkGraph(graph);
    const known = new Set(found.map(id));
    const fromServer = (server?.problems ?? []).filter(
      (problem) =>
        !known.has(id(problem)) &&
        problem.setting !== null &&
        !STRUCTURE_CODES.has(problem.code) &&
        valueOf(server?.graph ?? graph, problem) === valueOf(graph, problem),
    );
    return [...found, ...fromServer];
  }, [graph, server]);
  const leave = useCallback(
    (node: string, setting: string) =>
      setLeft((old) =>
        old.has(fieldKey(node, setting)) ? old : new Set(old).add(fieldKey(node, setting)),
      ),
    [],
  );
  const shows = (problem: Problem) => {
    if (problem.node === null) return attempted !== null;
    if (attempted?.has(problem.node)) return true;
    return problem.setting !== null && left.has(fieldKey(problem.node, problem.setting));
  };
  return {
    /** Every problem, shown or not: the Checklist lists them all. */
    all,
    /** Problems shown on a step's fields. */
    shownFor: (node: string) => all.filter((problem) => problem.node === node && shows(problem)),
    /** Steps marked on the canvas: those there were when the admin tried to publish. */
    marked: new Set(
      all.flatMap((problem) =>
        problem.node && attempted?.has(problem.node) ? [problem.node] : [],
      ),
    ),
    attempt: () => setAttempted(new Set(graph.nodes.map((node) => node.key))),
    leave,
  };
}
