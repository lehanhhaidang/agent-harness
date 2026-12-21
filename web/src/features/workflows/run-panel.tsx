"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  getWorkflowRunOptions,
  startWorkflowRunMutation,
  useApiErrorText,
  type WorkflowRunResponse,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { Button, Field, FieldControl, FormDialog, TextareaField } from "@/shared/ui";

import type { Graph } from "./graph";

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

/** Test run of the draft, asking for the Start node's inputs or a sample webhook body. */
export function RunDialog({
  workflowId,
  graph,
  disabled,
  onStarted,
  children,
}: {
  workflowId: string;
  /** The graph on the canvas, so the inputs asked are the ones just drawn. */
  graph: Graph;
  /** While the draft is saving: the run would start from the draft before the last change. */
  disabled: boolean;
  onStarted: (runId: string) => void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const start = useMutation(startWorkflowRunMutation());
  const startNode = graph.nodes.find((node) => node.type === "start");
  const inputs = Object.entries(
    ((startNode?.settings.inputs as { properties?: Record<string, { title?: string }> }) ?? {})
      .properties ?? {},
  );
  const [bodyError, setBodyError] = useState<string | null>(null);
  if (disabled) {
    return (
      <Button variant="secondary" disabled>
        {children}
      </Button>
    );
  }
  return (
    <FormDialog
      label={children}
      variant="secondary"
      title={t("workflows.testRun")}
      description={
        graph.nodes.some((node) => node.type === "send")
          ? `${t("workflows.testRunHint")} ${t("workflows.send.testRunWarning")}`
          : t("workflows.testRunHint")
      }
      cancelLabel={t("common.cancel")}
      submitLabel={t("workflows.run")}
      error={bodyError ?? (start.isError ? errorText(start.error) : null)}
      pending={start.isPending}
      onOpen={() => {
        start.reset();
        setBodyError(null);
      }}
      onSubmit={(form, close) => {
        let body: Record<string, unknown> | null = null;
        const raw = String(form.get("body") ?? "").trim();
        if (raw) {
          try {
            body = JSON.parse(raw);
          } catch {
            setBodyError(t("workflows.invalidBody"));
            return;
          }
        }
        const values = Object.fromEntries(
          inputs.map(([name]) => [name, String(form.get(name) ?? "")]),
        );
        start.mutate(
          { path: { workflow_id: workflowId }, body: { test: true, inputs: values, body } },
          {
            onSuccess: (started) => {
              onStarted(started.run_id);
              close();
            },
          },
        );
      }}
    >
      {inputs.map(([name, field]) => (
        <Field key={name} label={field.title ?? name}>
          <FieldControl name={name} />
        </Field>
      ))}
      {startNode?.settings.webhook || graph.nodes.some((node) => node.type === "filter") ? (
        <TextareaField
          label={t("workflows.sampleBody")}
          name="body"
          rows={4}
          placeholder='{"title": "Hello"}'
        />
      ) : null}
    </FormDialog>
  );
}

/** A node's inputs, outputs, and error in a run (spec P4-06, item 6). */
export function LastRun({ runId, nodeKey }: { runId: string | null; nodeKey: string }) {
  const { t } = useTranslation();
  const run = useRun(runId);
  if (!runId) return <p className="text-sm text-muted">{t("workflows.noRun")}</p>;
  if (!run.data) return null;
  return <NodeRunDetails run={run.data} nodeKey={nodeKey} />;
}

export function NodeRunDetails({ run, nodeKey }: { run: WorkflowRunResponse; nodeKey: string }) {
  const { t } = useTranslation();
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
          {node.error_code}: {node.error_message}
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
      <pre className="max-h-72 overflow-auto px-2 py-1 text-xs whitespace-pre-wrap">
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  );
}
