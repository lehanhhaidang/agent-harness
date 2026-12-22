"use client";

import { useQueries, useQuery } from "@tanstack/react-query";

import {
  getWorkflowNodeRunOptions,
  getWorkflowRunOptions,
  getWorkflowRunStateOptions,
  type WorkflowNodeRunResponse,
  type WorkflowNodeStateResponse,
  type WorkflowRunStatus,
} from "@/shared/api";

import type { Graph } from "./graph";

const POLL_MS = 1000;
const OPEN: ReadonlySet<WorkflowRunStatus> = new Set(["queued", "running", "waiting"]);

export const isOpen = (status: WorkflowRunStatus) => OPEN.has(status);

/** The runs list follows a run that is going closely, and otherwise only watches for new ones. */
export const runsPollMs = (runs?: readonly { status: WorkflowRunStatus }[]) =>
  runs?.some((run) => isOpen(run.status)) ? POLL_MS : 5 * POLL_MS;

/** How far a run is, without any step's data; asked every second while the run is open. */
export function useRunState(runId: string | null) {
  return useQuery({
    ...getWorkflowRunStateOptions({ path: { run_id: runId ?? "" } }),
    enabled: runId !== null,
    refetchInterval: ({ state }) => (state.data && !isOpen(state.data.status) ? false : POLL_MS),
  });
}

/** What a run was started with: its graph and where reused data came from. That never changes, so it is read once. */
export function useRunSnapshot(runId: string | null) {
  return useQuery({
    ...getWorkflowRunOptions({ path: { run_id: runId ?? "" } }),
    enabled: runId !== null,
    staleTime: Infinity,
    select: ({ graph, origins }) => ({ graph: graph as Graph, origins }),
  });
}

/** Reads a step's data again only when the run state says it moved on. */
function nodeRunOptions(runId: string | null, key: string, step?: WorkflowNodeStateResponse) {
  return {
    ...getWorkflowNodeRunOptions({ path: { run_id: runId ?? "", key } }),
    enabled: runId !== null && step !== undefined,
    refetchInterval: (query: { state: { data?: WorkflowNodeRunResponse; status: string } }) => {
      const { data, status } = query.state;
      const current = data?.status === step?.status && data?.attempts === step?.attempts;
      return current || status === "error" ? (false as const) : POLL_MS;
    },
  };
}

type Steps = readonly WorkflowNodeStateResponse[] | undefined;

/** One step's inputs and outputs in a run, loaded when it is on screen. */
export function useNodeRun(runId: string | null, key: string, steps: Steps) {
  return useQuery(
    nodeRunOptions(
      runId,
      key,
      steps?.find((step) => step.key === key),
    ),
  );
}

/** The same for several steps, by key; a step the run has not reached is missing. */
export function useNodeRuns(
  runId: string | null,
  keys: string[],
  steps: Steps,
): Map<string, WorkflowNodeRunResponse> {
  return useQueries({
    queries: keys.map((key) =>
      nodeRunOptions(
        runId,
        key,
        steps?.find((step) => step.key === key),
      ),
    ),
    combine: (results) =>
      new Map(results.flatMap(({ data }) => (data ? [[data.key, data] as const] : []))),
  });
}
