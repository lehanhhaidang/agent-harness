"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  apiErrorCode,
  type WorkflowRunResponse,
  type Attempt,
  listWorkflowRunsOptions,
  stopWorkflowRunMutation,
  listWorkflowAttemptsOptions,
  listWorkflowPinsOptions,
  putWorkflowPinMutation,
  deleteWorkflowPinMutation,
  useApiErrorText,
} from "@/shared/api";
import { Maximize2, Minimize2, X, TriangleAlert } from "lucide-react";
import { Payload } from "./payload";
import { useFormat } from "@/shared/i18n";
import { Button, CompactSelect, cx, Disclosure, IconButton } from "@/shared/ui";
import { outdated } from "./canvas-run";
import type { Graph, GraphNode } from "./graph";
import { WorkflowReconciliation } from "./control-settings";
import { WorkflowFileLinks } from "./resource-settings";
import { RunDialog, useRun } from "./run-panel";

type Selection = { workflowId: string; runId: string | null; onRun: (id: string) => void };
export function Timeline({
  workflowId,
  runId,
  onRun,
  select,
}: Selection & { select: (key: string) => void }) {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const stop = useMutation(stopWorkflowRunMutation());
  const errorText = useApiErrorText();
  const format = useFormat();
  const runs = useQuery({
    ...listWorkflowRunsOptions({ path: { workflow_id: workflowId } }),
    refetchInterval: runId ? 5000 : false,
  });
  const { data } = useRun(runId);
  const steps = new Map((data?.graph as Graph | undefined)?.nodes.map((step) => [step.key, step]));
  const nameOf = (key: string) => {
    const step = steps.get(key);
    return step ? step.title || t(`workflows.nodes.${step.type}`) : key;
  };
  const wanted = search.trim().toLowerCase();
  const shown = data?.nodes.filter(
    (n) =>
      (!filter || n.status === filter) &&
      (n.key.toLowerCase().includes(wanted) || nameOf(n.key).toLowerCase().includes(wanted)),
  );
  return (
    <footer className="flex shrink-0 items-center gap-2 overflow-x-auto border-t border-border bg-surface px-3 py-2 text-xs whitespace-nowrap">
      <WorkflowReconciliation workflowId={workflowId} />
      <CompactSelect
        className="w-56 shrink-0"
        label={t("workflows.editor.history")}
        value={runId ?? ""}
        onChange={(e) => onRun(e.target.value)}
      >
        <option disabled value="">
          {t("workflows.editor.history")}
        </option>
        {runs.data?.map((item) => (
          <option key={item.id} value={item.id}>
            {format.dateTime(item.created_at)} · {t(`workflows.states.${item.status}`)}
          </option>
        ))}
      </CompactSelect>
      {data && !data.finished_at ? (
        <Button
          size="sm"
          variant="danger"
          disabled={data.stop_requested || stop.isPending}
          onClick={() => stop.mutate({ path: { run_id: data.id } })}
        >
          {t("workflows.stop")}
        </Button>
      ) : null}
      {stop.isError ? (
        <p role="alert" className="text-danger">
          {errorText(stop.error)}
        </p>
      ) : null}
      {data ? (
        <>
          <span className="text-muted tabular-nums">
            {t("workflows.took", { ms: data.working_ms })}
          </span>
          <input
            className="h-7 w-32 shrink-0 rounded-control border border-border bg-surface px-2 placeholder:text-muted"
            value={search}
            aria-label={t("workflows.editor.searchLog")}
            placeholder={t("workflows.editor.searchLog")}
            onChange={(event) => setSearch(event.target.value)}
          />
          <CompactSelect
            className="w-32 shrink-0"
            label={t("workflows.canvas.filterByState")}
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="">{t("workflows.editor.all")}</option>
            {(["running", "succeeded", "failed", "skipped", "waiting"] as const).map((key) => (
              <option key={key} value={key}>
                {t(`workflows.states.${key}`)}
              </option>
            ))}
          </CompactSelect>
        </>
      ) : null}
      {shown?.map((n) => (
        <Button key={n.key} size="sm" variant="secondary" onClick={() => select(n.key)}>
          {nameOf(n.key)}
          <span className={n.status === "failed" ? "text-danger" : "text-muted"}>
            {t(`workflows.states.${n.status}`)}
            {n.attempts > 1 ? ` ×${n.attempts}` : null}
          </span>
        </Button>
      ))}
    </footer>
  );
}

type Props = Selection & {
  node: GraphNode;
  graph: Graph;
  disabled: boolean;
  revision: string;
  expanded: boolean;
  onExpand?: (value: boolean) => void;
  close: () => void;
  children: ReactNode;
};
export function Inspector(props: Props) {
  const { t } = useTranslation();
  const [tab, setTab] = useState("parameters");
  const { expanded, children, node, close, runId } = props;
  const errorText = useApiErrorText();
  const { data: response, error: runError } = useRun(runId);
  const run = response?.id === runId && !runError ? response : undefined;
  const result = run?.nodes.find((n) => n.key === node.key);
  const attempts = useQuery({
    ...listWorkflowAttemptsOptions({ path: { run_id: runId ?? "" } }),
    enabled: !!runId,
    refetchInterval: run && !run.finished_at ? 1500 : false,
  });
  const choices = !run ? [] : (attempts.data?.filter((a) => a.key === node.key) ?? []);
  const scope = JSON.stringify([runId, node.key]);
  const [selection, setSelection] = useState<{ scope: string; attempt?: number }>({ scope });
  if (selection.scope !== scope) setSelection({ scope });
  const number = selection.scope === scope ? selection.attempt : undefined;
  const setNumber = (attempt: number) => setSelection({ scope, attempt });
  const attempt = choices.find((a) => a.attempt === number) ?? choices.at(-1);
  const current = attempt ?? result;
  const [jump, setJump] = useState<{
    revision: number;
    scope: string;
    index: number;
    field?: (string | number)[];
  }>();
  const attemptScope = scope + String(attempt?.attempt);
  const snapshot = (run?.graph as Graph | undefined)?.nodes.find((n) => n.key === node.key);
  const source = snapshot?.settings.source as
    | { node_key?: string; port?: string; path?: (string | number)[] }
    | undefined;
  const failure = current?.error_message?.match(/^Item (\d+): (.*)$/);
  const rules = Array.isArray(snapshot?.settings.rules) ? snapshot.settings.rules : [];
  const field = rules.find(
    (rule) =>
      Array.isArray(rule?.path) &&
      failure?.[2]?.startsWith(
        "[" +
          rule.path
            .map((k: unknown) => (typeof k === "string" ? "'" + k + "'" : String(k)))
            .join(", ") +
          "]",
      ),
  )?.path;
  const expired = [
    apiErrorCode(runError),
    apiErrorCode(attempts.error),
    current?.error_code,
  ].includes("payload_expired");
  const stale = run && outdated(props.graph, run.graph as Graph).has(node.key);
  const canPin =
    !!runId &&
    run?.id === runId &&
    !props.disabled &&
    !stale &&
    result?.status === "succeeded" &&
    attempt?.attempt === result.attempts &&
    attempts.isSuccess;

  return (
    <div
      className={cx(
        "flex min-h-0 flex-col border-l border-border bg-surface",
        expanded
          ? "absolute inset-0 z-30"
          : "absolute inset-0 z-30 md:relative md:inset-auto md:z-10 md:w-96 md:shrink-0",
      )}
    >
      <div className="flex items-center gap-1.5 border-b border-border py-2 pr-2 pl-4">
        <h2 className="min-w-0 flex-1 truncate text-sm font-semibold">
          {node.title || t(`workflows.nodes.${node.type}`)}
        </h2>
        {node.type === "start"
          ? null
          : (["until", "node"] as const).map((mode) => (
              <RunDialog
                key={mode}
                mode={mode}
                target={node.key}
                revision={props.revision}
                graph={props.graph}
                workflowId={props.workflowId}
                disabled={props.disabled}
                onStarted={props.onRun}
                variant={mode === "node" ? "secondary" : "ghost"}
              >
                {t(`workflows.editor.${mode}`)}
              </RunDialog>
            ))}
        {props.onExpand ? (
          <span className="contents max-md:hidden">
            <IconButton
              label={t(expanded ? "workflows.editor.minimize" : "workflows.editor.expand")}
              onClick={() => props.onExpand?.(!expanded)}
            >
              {expanded ? (
                <Minimize2 size={16} aria-hidden="true" />
              ) : (
                <Maximize2 size={16} aria-hidden="true" />
              )}
            </IconButton>
          </span>
        ) : null}
        <IconButton label={t("workflows.editor.close")} onClick={close}>
          <X size={16} aria-hidden="true" />
        </IconButton>
      </div>
      {stale || expired || attempts.isError || runError ? (
        <p
          role={stale && !expired && !runError && !attempts.isError ? "status" : "alert"}
          className="border-b border-border bg-warning/10 px-4 py-1.5 text-xs"
        >
          {expired
            ? t("workflows.editor.expired")
            : runError || attempts.isError
              ? errorText(runError ?? attempts.error)
              : t("workflows.editor.stale")}
        </p>
      ) : null}
      <div className="flex items-center justify-between gap-3 border-b border-border px-4 text-sm">
        <div className={cx("flex gap-4", expanded && "lg:hidden")}>
          {(["input", "parameters", "output"] as const).map((key) => (
            <button
              type="button"
              aria-pressed={key === tab}
              className="-mb-px cursor-pointer border-b-2 border-transparent py-2 font-medium text-muted hover:text-foreground aria-pressed:border-primary aria-pressed:text-foreground"
              key={key}
              onClick={() => setTab(key)}
            >
              {t(`workflows.editor.${key}`)}
            </button>
          ))}
        </div>
        {attempt ? (
          <CompactSelect
            className="my-1.5"
            label={t("workflows.editor.attempt")}
            value={attempt.attempt}
            onChange={(e) => {
              setNumber(Number(e.target.value));
            }}
          >
            {choices.map((a) => (
              <option key={a.attempt} value={a.attempt}>
                {t("workflows.editor.attempt")} {a.attempt} · {t(`workflows.states.${a.status}`)}
              </option>
            ))}
          </CompactSelect>
        ) : null}
      </div>
      <div
        className={cx(
          "grid min-h-0 flex-1 grid-rows-1 bg-foreground/[0.025]",
          expanded && "lg:grid-cols-[1fr_minmax(24rem,32%)_1fr]",
        )}
      >
        {(["input", "parameters", "output"] as const).map((part) => (
          <div
            key={part}
            className={cx(
              "min-w-0 overflow-auto border-r border-border last:border-r-0",
              tab !== part && "hidden",
              expanded && "lg:block",
            )}
          >
            {part === "parameters" ? (
              children
            ) : !expired ? (
              <DataPanel
                key={attemptScope}
                focus={part === "input" && jump?.scope === attemptScope ? jump : undefined}
                binding={source}
                onLocate={
                  failure && source?.node_key
                    ? () => {
                        setTab("input");
                        setJump((prev) => ({
                          revision: (prev?.revision ?? 0) + 1,
                          scope: attemptScope,
                          index: Number(failure[1]) - 1,
                          field,
                        }));
                      }
                    : undefined
                }
                {...props}
                run={run}
                current={current}
                canPin={canPin}
                part={part}
              />
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}

type DataProps = Props & {
  part: "input" | "output";
  run?: WorkflowRunResponse;
  current?: Attempt | WorkflowRunResponse["nodes"][number];
  canPin: boolean;
  onLocate?: () => void;
  focus?: { revision: number; index: number; field?: (string | number)[] };
  binding?: { node_key?: string; port?: string; path?: (string | number)[] };
};
function DataPanel({
  part,
  node,
  workflowId,
  runId,
  run,
  current,
  canPin,
  onLocate,
  focus,
  binding,
}: DataProps) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const result = run?.nodes.find((n) => n.key === node.key);
  const pins = useQuery(listWorkflowPinsOptions({ path: { workflow_id: workflowId } }));
  const pin = useMutation(putWorkflowPinMutation());
  const remove = useMutation(deleteWorkflowPinMutation());
  const [port, setPort] = useState("");
  const ports = Object.keys(current?.ports ?? {});
  const handle = port || ports[0] || result?.handle || "out";
  const output = current?.ports[handle] ?? current?.outputs;
  const path = { workflow_id: workflowId, key: node.key, handle };
  const pinned = pins.data?.find((p) => p.key === node.key && p.handle === handle);
  const error = pin.error ?? remove.error ?? pins.error;
  const snapshot = run?.graph as Graph | undefined;
  const incoming = snapshot?.edges.filter((edge) => edge.target === node.key) ?? [];
  const refresh = () => {
    void pins.refetch();
  };
  return (
    <section className="space-y-4 p-4 text-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
        {t(`workflows.editor.${part}`)}
      </h3>
      {error ? (
        <p role="alert" className="text-danger">
          {errorText(error)}
        </p>
      ) : null}
      {part === "output" ? (
        <>
          {current?.error_code ? (
            <div role="alert" className="flex flex-col items-start gap-2 text-danger">
              <p>
                <TriangleAlert size={16} aria-hidden="true" className="inline" />{" "}
                {current.error_code} {current.error_message}
              </p>
              {onLocate ? (
                <Button size="sm" variant="secondary" onClick={onLocate}>
                  {t("workflows.editor.goTo")}
                </Button>
              ) : null}
            </div>
          ) : null}
          {ports.length > 1 ? (
            <CompactSelect
              className="self-start"
              label={t("workflows.editor.output")}
              value={handle}
              onChange={(e) => setPort(e.target.value)}
            >
              {ports.map((key) => (
                <option key={key}>{key}</option>
              ))}
            </CompactSelect>
          ) : null}
          {run?.origins[node.key]?.[handle] ? (
            <code className="block text-xs">{run.origins[node.key]?.[handle]}</code>
          ) : null}
          {pinned ? (
            <p className="text-xs text-muted">
              {t("workflows.canvas.pinnedAt", { at: format.dateTime(pinned.updated_at) })}
            </p>
          ) : null}
          {pinned ? (
            <Button
              variant="secondary"
              disabled={remove.isPending}
              onClick={() => remove.mutate({ path }, { onSuccess: refresh })}
            >
              {t("workflows.editor.unpin")}
            </Button>
          ) : node.definition?.pinnable && output && current?.status === "succeeded" ? (
            <Button
              variant="secondary"
              disabled={pin.isPending || !canPin}
              onClick={() =>
                pin.mutate(
                  { path, body: { outputs: output, source_run_id: runId } },
                  { onSuccess: refresh },
                )
              }
            >
              {t("workflows.editor.pin")}
            </Button>
          ) : null}
          <WorkflowFileLinks value={output} />
          <Payload
            key={handle}
            value={output ?? (!runId ? pinned?.outputs : undefined)}
            source={node.key}
            port={handle}
          />
        </>
      ) : (
        <>
          {incoming.length ? null : <p className="text-muted">{t("workflows.canvas.noInput")}</p>}
          {incoming.map((edge) => {
            const upstream = run?.nodes.find((n) => n.key === edge.source);
            const value =
              upstream?.ports[edge.handle] ??
              (upstream?.handle === edge.handle ? upstream.outputs : undefined);
            const bound = binding?.node_key === edge.source && binding.port === edge.handle;
            const step = snapshot?.nodes.find((n) => n.key === edge.source);
            return (
              <div key={JSON.stringify(edge)} className="flex flex-col gap-2">
                <h4 className="font-medium">
                  {step ? step.title || t(`workflows.nodes.${step.type}`) : edge.source}
                  {edge.handle === "out" ? null : (
                    <span className="text-muted"> · {edge.handle}</span>
                  )}
                </h4>
                <Payload
                  key={bound ? focus?.revision : undefined}
                  focus={bound ? focus : undefined}
                  path={bound ? binding.path : undefined}
                  value={value}
                  source={edge.source}
                  port={edge.handle}
                />
              </div>
            );
          })}
          {current?.inputs ? (
            <Disclosure variant="inline" title={t("workflows.canvas.resolvedSettings")}>
              <Payload value={current.inputs} source="" port="in" />
            </Disclosure>
          ) : null}
        </>
      )}
    </section>
  );
}
