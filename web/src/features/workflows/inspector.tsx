"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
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
import { apiErrorCode } from "@/shared/api";
import { Button, cx } from "@/shared/ui";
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
  const runs = useQuery({
    ...listWorkflowRunsOptions({ path: { workflow_id: workflowId } }),
    refetchInterval: runId ? 5000 : false,
  });
  const { data } = useRun(runId);
  return (
    <footer className="flex shrink-0 items-center gap-3 overflow-x-auto border-t border-border bg-surface px-3 py-2 text-xs whitespace-nowrap">
      <WorkflowReconciliation workflowId={workflowId} />
      <select
        className="max-w-56 rounded-control border border-border bg-surface p-1"
        aria-label={t("workflows.editor.history")}
        value={runId ?? ""}
        onChange={(e) => onRun(e.target.value)}
      >
        <option disabled value="">
          {t("workflows.editor.history")}
        </option>
        {runs.data?.map((item) => (
          <option key={item.id} value={item.id}>
            {new Date(item.created_at).toLocaleString()} · {t(`workflows.states.${item.status}`)}
          </option>
        ))}
      </select>
      {data ? (
        <strong>
          {t(`workflows.states.${data.status}`)} · {data.working_ms} ms
        </strong>
      ) : null}
      {data && !data.finished_at ? (
        <Button
          variant="danger"
          disabled={data.stop_requested || stop.isPending}
          onClick={() => stop.mutate({ path: { run_id: data.id } })}
        >
          {t("workflows.stop")}
        </Button>
      ) : null}
      {stop.isError ? <p role="alert">{errorText(stop.error)}</p> : null}
      {data ? (
        <>
          <input
            className="w-32 rounded-control border border-border p-1"
            value={search}
            aria-label={t("workflows.editor.searchLog")}
            placeholder={t("workflows.editor.searchLog")}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select
            className="bg-surface"
            aria-label={t("workflows.editor.all")}
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="">{t("workflows.editor.all")}</option>
            {(["running", "succeeded", "failed", "skipped", "waiting"] as const).map((key) => (
              <option key={key} value={key}>
                {t(`workflows.states.${key}`)}
              </option>
            ))}
          </select>
        </>
      ) : null}
      {data?.nodes
        .filter(
          (n) =>
            (!filter || n.status === filter) && n.key.toLowerCase().includes(search.toLowerCase()),
        )
        .map((n) => (
          <button
            key={n.key}
            type="button"
            className={cx(
              "cursor-pointer rounded-control border border-border px-2 py-1 hover:bg-foreground/5",
              n.status === "failed" && "text-danger",
            )}
            onClick={() => select(n.key)}
          >
            {n.key} · {t(`workflows.states.${n.status}`)} {n.attempts > 1 ? "×" + n.attempts : ""}
          </button>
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
          : "absolute inset-y-0 right-0 z-10 w-full md:relative md:w-96 md:shrink-0",
      )}
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-surface px-3 py-2">
        <strong className="max-w-60 truncate text-sm">
          {node.title || t(`workflows.nodes.${node.type}`)}
        </strong>
        {(["node", "until"] as const).map((mode) => (
          <RunDialog
            key={mode}
            mode={mode}
            target={node.key}
            revision={props.revision}
            graph={props.graph}
            workflowId={props.workflowId}
            disabled={props.disabled}
            onStarted={props.onRun}
          >
            {t(`workflows.editor.${mode}`)}
          </RunDialog>
        ))}
        {attempt ? (
          <select
            className="bg-surface"
            aria-label={t("workflows.editor.attempt")}
            value={attempt.attempt}
            onChange={(e) => {
              setNumber(Number(e.target.value));
            }}
          >
            {choices.map((a) => (
              <option key={a.attempt} value={a.attempt}>
                {t("workflows.editor.attempt")} {a.attempt} · {a.source} ·{" "}
                {t(`workflows.states.${a.status}`)}
              </option>
            ))}
          </select>
        ) : null}
        {stale ? (
          <span role="status" className="text-xs">
            {t("workflows.editor.stale")}
          </span>
        ) : null}
        {expired ? (
          <span role="alert">{t("workflows.editor.expired")}</span>
        ) : attempts.isError || runError ? (
          <span role="alert">{errorText(runError ?? attempts.error)}</span>
        ) : null}
        {props.onExpand ? (
          <button
            type="button"
            className="ml-auto rounded-control p-2 hover:bg-foreground/5"
            aria-label={t(expanded ? "workflows.editor.minimize" : "workflows.editor.expand")}
            onClick={() => props.onExpand?.(!expanded)}
          >
            {expanded ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </button>
        ) : null}
        <button
          type="button"
          className="cursor-pointer rounded-control p-2 hover:bg-foreground/5"
          aria-label={t("workflows.editor.close")}
          onClick={close}
        >
          <X size={16} />
        </button>
      </div>
      <div
        className={cx("flex gap-3 border-b border-border px-3 text-sm", expanded && "lg:hidden")}
      >
        {(["input", "parameters", "output"] as const).map((key) => (
          <button
            type="button"
            aria-pressed={key === tab}
            className="border-b-2 border-transparent py-2 aria-pressed:border-primary aria-pressed:text-primary"
            key={key}
            onClick={() => setTab(key)}
          >
            {t(`workflows.editor.${key}`)}
          </button>
        ))}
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
  const refresh = () => {
    void pins.refetch();
  };
  return (
    <section className="space-y-4 p-4 text-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
        {t(`workflows.editor.${part}`)} · {node.key}
      </h3>
      {error ? (
        <p role="alert" className="text-danger">
          {errorText(error)}
        </p>
      ) : null}
      {part === "output" ? (
        <>
          {current?.error_code ? (
            <p role="alert" className="text-danger">
              <TriangleAlert size={16} className="inline" /> {current.error_code}{" "}
              {current.error_message}
              {onLocate ? (
                <button
                  type="button"
                  className="mt-2 block rounded-control border border-danger/30 px-2 py-1 font-medium"
                  onClick={onLocate}
                >
                  {t("workflows.editor.goTo")}
                </button>
              ) : null}
            </p>
          ) : null}
          {ports.length > 1 ? (
            <select
              className="bg-surface"
              aria-label={t("workflows.editor.output")}
              value={handle}
              onChange={(e) => setPort(e.target.value)}
            >
              {ports.map((key) => (
                <option key={key}>{key}</option>
              ))}
            </select>
          ) : null}
          {run?.origins[node.key]?.[handle] ? (
            <code className="block text-xs">{run.origins[node.key]?.[handle]}</code>
          ) : null}
          {pinned ? (
            <p className="text-xs">
              {new Date(pinned.updated_at).toLocaleString()} {pinned.source_run_id}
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
          <Payload value={current?.inputs} source="" port="in" />
          {((run?.graph as Graph | undefined)?.edges ?? [])
            .filter((edge) => edge.target === node.key)
            .map((edge) => {
              const upstream = run?.nodes.find((n) => n.key === edge.source);
              const value =
                upstream?.ports[edge.handle] ??
                (upstream?.handle === edge.handle ? upstream.outputs : undefined);
              const bound = binding?.node_key === edge.source && binding.port === edge.handle;
              return (
                <div key={JSON.stringify(edge)}>
                  <h4 className="my-2 font-mono">
                    {edge.source} · {edge.handle}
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
        </>
      )}
    </section>
  );
}
