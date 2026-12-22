"use client";

import { useEffect, useRef, useState } from "react";

import { apiErrorCode, type ProblemResponse } from "@/shared/api";

import type { Graph } from "./graph";
import { useSaveWorkflowDraft } from "./workflow-queries";

export type SaveStatus = "idle" | "saving" | "saved" | "conflict" | "error";

/** Problems the API found, with the graph it found them in. */
export type ServerCheck = { graph: Graph; problems: ProblemResponse[] };

const SAVE_DELAY_MS = 700;

type Sent = {
  serialized: string;
  /** Null when the save failed. */ revision: Promise<string | null>;
};

/**
 * Saves the draft shortly after each edit. The local revision only advances after the server acknowledges the exact
 * snapshot. Leaving the editor saves what is still waiting, so a quick edit before a click elsewhere is not lost.
 */
export function useAutosave(workflowId: string, graph: Graph, initialRevision: string) {
  const serialized = JSON.stringify(graph);
  const [ack, setAck] = useState({ serialized, revision: initialRevision });
  const [server, setServer] = useState<ServerCheck | null>(null);
  const { mutateAsync, isPending, isError, error, reset } = useSaveWorkflowDraft();
  const dirty = ack.serialized !== serialized;
  const last = useRef<Sent | null>(null);
  useEffect(() => {
    if (!dirty || isPending || isError) return;
    const timer = setTimeout(() => {
      const sent = JSON.parse(serialized) as Graph;
      const revision = mutateAsync({
        path: { workflow_id: workflowId },
        body: { graph: sent, expected_draft_updated_at: ack.revision },
      }).then(
        (result) => {
          setAck({ serialized, revision: result.updated_at });
          setServer({ graph: sent, problems: result.problems });
          return result.updated_at;
        },
        () => null, // `isError` reports it.
      );
      last.current = { serialized, revision };
    }, SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [dirty, isPending, isError, serialized, ack.revision, workflowId, mutateAsync]);

  const unsaved = useRef<{ serialized: string; revision: string } | null>(null);
  useEffect(() => {
    unsaved.current = dirty && !isError ? { serialized, revision: ack.revision } : null;
  });
  useEffect(
    () => () => {
      const left = unsaved.current;
      const sent = last.current;
      if (!left || sent?.serialized === left.serialized) return;
      void Promise.resolve(sent ? sent.revision : left.revision).then((revision) => {
        if (revision === null) return;
        return mutateAsync({
          path: { workflow_id: workflowId },
          body: { graph: JSON.parse(left.serialized), expected_draft_updated_at: revision },
        }).catch(() => undefined);
      });
    },
    [workflowId, mutateAsync],
  );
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
