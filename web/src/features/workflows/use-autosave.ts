"use client";

import { useEffect, useState } from "react";

import { apiErrorCode, type ProblemResponse } from "@/shared/api";

import type { Graph } from "./graph";
import { useSaveWorkflowDraft } from "./workflow-queries";

export type SaveStatus = "idle" | "saving" | "saved" | "conflict" | "error";

/** Problems the API found, with the graph it found them in. */
export type ServerCheck = { graph: Graph; problems: ProblemResponse[] };

const SAVE_DELAY_MS = 700;

/** Only advance the local revision after the server acknowledges this exact snapshot. */
export function useAutosave(workflowId: string, graph: Graph, initialRevision: string) {
  const serialized = JSON.stringify(graph);
  const [ack, setAck] = useState({ serialized, revision: initialRevision });
  const [server, setServer] = useState<ServerCheck | null>(null);
  const { mutate, isPending, isError, error, reset } = useSaveWorkflowDraft();
  const dirty = ack.serialized !== serialized;
  useEffect(() => {
    if (!dirty || isPending || isError) return;
    const timer = setTimeout(() => {
      const sent = JSON.parse(serialized) as Graph;
      mutate(
        {
          path: { workflow_id: workflowId },
          body: { graph: sent, expected_draft_updated_at: ack.revision },
        },
        {
          onSuccess: (result) => {
            setAck({ serialized, revision: result.updated_at });
            setServer({ graph: sent, problems: result.problems });
          },
        },
      );
    }, SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [dirty, isPending, isError, serialized, ack.revision, workflowId, mutate]);
  useEffect(() => {
    if (!dirty && !isPending) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, isPending]);
  const status: SaveStatus = isError
    ? apiErrorCode(error) === "draft_conflict"
      ? "conflict"
      : "error"
    : dirty || isPending
      ? "saving"
      : server
        ? "saved"
        : "idle";
  return {
    status,
    server,
    report: (problems: ProblemResponse[]) => setServer({ graph, problems }),
    retry: reset,
    revision: ack.revision,
  };
}
