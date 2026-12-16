"use client";

import { useEffect, useRef, useState } from "react";

import type { ProblemResponse } from "@/shared/api";

import type { Graph } from "./graph";
import { useSaveWorkflowDraft } from "./workflow-queries";

export type SaveStatus = "idle" | "saving" | "saved" | "error";

/** Problems the API found, with the graph it found them in. */
export type ServerCheck = { graph: Graph; problems: ProblemResponse[] };

const SAVE_DELAY_MS = 700;

/**
 * Saves the draft a moment after each change. Nothing is saved until the graph differs from the one loaded or
 * last saved, so opening the canvas never writes over the draft. Each save also returns what the API checks that
 * the canvas cannot (a cron expression, how often a schedule runs), kept with the graph it was found in.
 */
export function useAutosave(workflowId: string, graph: Graph) {
  const save = useSaveWorkflowDraft();
  const [saved, setSaved] = useState(false);
  const [server, setServer] = useState<ServerCheck | null>(null);
  const serialized = JSON.stringify(graph);
  const lastSaved = useRef(serialized);
  const { mutate } = save;
  useEffect(() => {
    if (serialized === lastSaved.current) return;
    const timer = setTimeout(() => {
      lastSaved.current = serialized;
      const sent = JSON.parse(serialized) as Graph;
      mutate(
        { path: { workflow_id: workflowId }, body: { graph: sent } },
        {
          onSuccess: (result) => {
            setSaved(true);
            setServer({ graph: sent, problems: result.problems });
          },
        },
      );
    }, SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [serialized, workflowId, mutate]);
  let status: SaveStatus = saved ? "saved" : "idle";
  if (save.isError) status = "error";
  if (save.isPending) status = "saving";
  /** Problems the API reported on publish, for the graph on the canvas now. */
  const report = (problems: ProblemResponse[]) => setServer({ graph, problems });
  return { status, server, report };
}
