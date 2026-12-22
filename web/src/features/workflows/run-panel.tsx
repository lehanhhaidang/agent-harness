"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { getWorkflowRunOptions, type WorkflowRunResponse } from "@/shared/api";
import { ROUTES } from "@/shared/routes";

import { useRunErrorText } from "./problem-text";

export { RunDialog, useQuickRun } from "./quick-run";

const POLL_MS = 1000;
const OPEN = new Set(["queued", "running", "waiting"]);

/** A run, read again every second while it is not finished (spec P4-06, item 6). */
export function useRun(runId: string | null) {
  return useQuery({
    ...getWorkflowRunOptions({ path: { run_id: runId ?? "" } }),
    enabled: Boolean(runId),
    refetchInterval: (query) =>
      query.state.data && !OPEN.has(query.state.data.status) ? false : POLL_MS,
  });
}

/** Each node's state in a run, by key. */
export function useRunStates(runId: string | null): Record<string, string> {
  const run = useRun(runId);
  return Object.fromEntries((run.data?.nodes ?? []).map((node) => [node.key, node.status]));
}

/** A node's inputs, outputs, and error in a run (spec P4-06, item 6). */
export function NodeRunDetails({ run, nodeKey }: { run: WorkflowRunResponse; nodeKey: string }) {
  const { t } = useTranslation();
  const errorText = useRunErrorText();
  const node = run.nodes.find((item) => item.key === nodeKey);
  if (!node) return <p className="text-sm text-muted">{t("workflows.notReached")}</p>;
  const took =
    node.started_at && node.finished_at
      ? Math.max(0, Date.parse(node.finished_at) - Date.parse(node.started_at))
      : null;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex flex-wrap gap-3 text-xs text-muted">
        <span>{t(`workflows.states.${node.status}`)}</span>
        {took !== null ? <span>{t("workflows.took", { ms: took })}</span> : null}
        {node.attempts > 1 ? (
          <span>{t("workflows.attempts", { count: node.attempts })}</span>
        ) : null}
        {node.input_tokens || node.output_tokens ? (
          <span>
            {t("workflows.tokens", { input: node.input_tokens, output: node.output_tokens })}
          </span>
        ) : null}
      </div>
      {node.status === "waiting" ? (
        <Link href={ROUTES.approvals} className="text-primary hover:underline">
          {t("workflows.waitingLink")}
        </Link>
      ) : null}
      {node.error_code ? (
        <p role="alert" className="text-danger">
          {errorText({ code: node.error_code })}
          {node.error_message ? (
            <span className="block text-xs text-muted">{node.error_message}</span>
          ) : null}
        </p>
      ) : null}
      <Json label={t("workflows.inputs")} value={node.inputs} />
      <Json label={t("workflows.outputs")} value={node.outputs} />
    </div>
  );
}

function Json({ label, value }: { label: string; value: unknown }) {
  return (
    <details open className="rounded-control border border-border">
      <summary className="cursor-pointer px-2 py-1 text-xs font-medium">{label}</summary>
      <pre className="max-h-72 overflow-y-auto px-2 py-1 text-xs whitespace-pre-wrap">
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  );
}
