"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  getWorkflowRunOptions,
  planWorkflowTestMutation,
  runWorkflowTestMutation,
  type DraftTest,
  apiErrorCode,
  useApiErrorText,
  type WorkflowRunResponse,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Button,
  type ButtonVariant,
  Field,
  FieldControl,
  FormDialog,
  TextareaField,
} from "@/shared/ui";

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
  revision,
  target,
  mode = "workflow",
  workflowId,
  graph,
  disabled,
  onStarted,
  variant = "secondary",
  children,
}: {
  workflowId: string;
  revision: string;
  target?: string;
  mode?: "node" | "until" | "workflow";
  /** The graph on the canvas, so the inputs asked are the ones just drawn. */
  graph: Graph;
  /** While the draft is saving: the run would start from the draft before the last change. */
  disabled: boolean;
  onStarted: (runId: string) => void;
  /** Style of the opening button. */
  variant?: ButtonVariant;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const start = useMutation(runWorkflowTestMutation());
  const preview = useMutation(planWorkflowTestMutation());
  const plan = preview.data;
  const confirming = useRef(false);
  const failure = start.error ?? preview.error;
  const startNode = graph.nodes.find((node) => node.type === "start");
  const inputs = Object.entries(
    ((startNode?.settings.inputs as { properties?: Record<string, { title?: string }> }) ?? {})
      .properties ?? {},
  );
  const [bodyError, setBodyError] = useState<string | null>(null);
  if (disabled) {
    return (
      <Button variant={variant} disabled>
        {children}
      </Button>
    );
  }
  return (
    <FormDialog
      label={children}
      variant={variant}
      title={t("workflows.testRun")}
      description={
        graph.nodes.some((node) => node.type === "send")
          ? `${t("workflows.testRunHint")} ${t("workflows.send.testRunWarning")}`
          : t("workflows.testRunHint")
      }
      cancelLabel={t("common.cancel")}
      submitLabel={plan ? t("workflows.editor.confirm") : t("workflows.editor.plan")}
      error={bodyError ?? (failure ? (apiErrorCode(failure) ?? errorText(failure)) : null)}
      pending={start.isPending || preview.isPending}
      onOpen={() => {
        confirming.current = false;
        start.reset();
        preview.reset();
        setBodyError(null);
      }}
      onSubmit={(form, close) => {
        if (plan && preview.variables) {
          if (confirming.current) return;
          confirming.current = true;
          start.mutate(
            {
              path: { workflow_id: workflowId },
              body: { ...preview.variables.body, confirm_actions: true, plan_id: plan.plan_id },
            },
            {
              onError: () => {
                confirming.current = false;
              },
              onSuccess: (result) => {
                onStarted(result.run_id);
                close();
              },
            },
          );
          return;
        }
        setBodyError(null);
        let samples: DraftTest["samples"];
        try {
          samples = JSON.parse(String(form.get("samples") || "{}"));
        } catch {
          setBodyError(t("workflows.invalidBody"));
          return;
        }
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
        preview.mutate({
          path: { workflow_id: workflowId },
          body: {
            request_id: crypto.randomUUID(),
            expected_draft_updated_at: revision,
            mode,
            target,
            inputs: values,
            body,
            samples,
            ignore_pins: form.has("ignore_pins"),
          },
        });
      }}
    >
      {plan ? (
        <div className="space-y-3 text-sm">
          {(["execute", "reuse", "costly", "actions"] as const).map((k) =>
            plan[k].length ? (
              <div key={k}>
                <strong className={k === "actions" ? "text-danger" : ""}>
                  {t(`workflows.editor.${k}`)}
                </strong>
                <p>{plan[k].join(" → ")}</p>
              </div>
            ) : null,
          )}
          <Button
            type="button"
            variant="secondary"
            disabled={start.isPending}
            onClick={() => {
              preview.reset();
              start.reset();
            }}
          >
            {t("workflows.editor.previous")}
          </Button>
        </div>
      ) : null}
      <fieldset hidden={!!plan} className="space-y-3">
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
        <TextareaField
          name="samples"
          label={t("workflows.editor.samples")}
          rows={3}
          placeholder={'{"fetch":{"items":[]}}'}
        />
        <label className="text-sm">
          <input type="checkbox" name="ignore_pins" /> {t("workflows.editor.ignore")}
        </label>
      </fieldset>
    </FormDialog>
  );
}

/** A node's inputs, outputs, and error in a run (spec P4-06, item 6). */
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
