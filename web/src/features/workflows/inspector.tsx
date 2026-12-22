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
  close: () => void;
  children: ReactNode;
};
export function Inspector(props: Props) {
  const { t } = useTranslation();
  const [tab, setTab] = useState("parameters");
  const { expanded, children, node, close, runId } = props;
  const errorText = useApiErrorText();
  const { data: run } = useRun(runId);
  const result = run?.nodes.find((n) => n.key === node.key);
  const attempts = useQuery({
    ...listWorkflowAttemptsOptions({ path: { run_id: runId ?? "" } }),
    enabled: !!runId,
    refetchInterval: run && !run.finished_at ? 1500 : false,
  });
  const choices = attempts.data?.filter((a) => a.key === node.key) ?? [];
  const scope = JSON.stringify([runId, node.key]);
  const [selection, setSelection] = useState<{ scope: string; attempt?: number }>({ scope });
  if (selection.scope !== scope) setSelection({ scope });
  const number = selection.scope === scope ? selection.attempt : undefined;
  const setNumber = (attempt: number) => setSelection({ scope, attempt });
  const attempt = choices.find((a) => a.attempt === number) ?? choices.at(-1);
  const current = attempt ?? result;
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
      <div className="flex flex-wrap items-center gap-2 border-b border-border p-2">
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
        {attempts.isError ? <span role="alert">{errorText(attempts.error)}</span> : null}
        <button
          type="button"
          className="ml-auto cursor-pointer px-2 text-lg"
          aria-label={t("workflows.editor.close")}
          onClick={close}
        >
          ×
        </button>
      </div>
      <div className={cx("flex gap-3 p-2 text-sm", expanded && "lg:hidden")}>
        {(["input", "parameters", "output"] as const).map((key) => (
          <button
            type="button"
            aria-pressed={key === tab}
            className="aria-pressed:text-primary"
            key={key}
            onClick={() => setTab(key)}
          >
            {t(`workflows.editor.${key}`)}
          </button>
        ))}
      </div>
      <div
        className={cx(
          "grid min-h-0 flex-1 grid-rows-1",
          expanded && "lg:grid-cols-[1fr_minmax(24rem,32%)_1fr]",
        )}
      >
        {(["input", "parameters", "output"] as const).map((part) => (
          <div
            key={part}
            className={cx(
              "min-w-0 overflow-auto",
              tab !== part && "hidden",
              expanded && "lg:block",
            )}
          >
            {part === "parameters" ? (
              children
            ) : expanded || tab === part ? (
              <DataPanel
                key={scope + String(attempt?.attempt)}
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
};
function DataPanel({ part, node, workflowId, runId, run, current, canPin }: DataProps) {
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
    <section className="space-y-3 p-3 text-sm">
      <h3 className="font-semibold">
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
              {current.error_code} {current.error_message}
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
              return (
                <div key={JSON.stringify(edge)}>
                  <h4 className="my-2 font-mono">
                    {edge.source} · {edge.handle}
                  </h4>
                  <Payload value={value} source={edge.source} port={edge.handle} />
                </div>
              );
            })}
        </>
      )}
    </section>
  );
}

function Payload({
  value,
  source,
  port,
}: {
  value: Record<string, unknown> | undefined;
  source: string;
  port: string;
}) {
  const { t } = useTranslation();
  const [view, setView] = useState("schema");
  const [page, setPage] = useState(0);
  if (!value) return <p className="text-xs text-muted">{t("workflows.editor.empty")}</p>;
  const collection = Object.entries(value).find(([, val]) => Array.isArray(val));
  const rows: unknown[] = collection ? (collection[1] as unknown[]) : [value];
  const start = page * 50;
  const items = rows.slice(start, start + 50);
  const fields = Array.from(new Set(items.flatMap((row) => Object.keys(record(row)))));
  const json = collection ? { ...value, [collection[0]]: items } : value;
  function field(path: (string | number)[], val: unknown) {
    return (
      <span
        draggable={!!source}
        className="cursor-grab font-mono text-xs text-primary"
        onDragStart={(event) => {
          event.dataTransfer.setData(
            "application/x-workflow-binding",
            JSON.stringify({
              node_key: source,
              port,
              path,
              kind: Array.isArray(val) ? "array" : typeof val,
            }),
          );
          if (path.every((key) => typeof key === "string" && /^\w+$/.test(key)))
            event.dataTransfer.setData("text/plain", "{{" + [source, ...path].join(".") + "}}");
        }}
      >
        {String(path.at(-1))}
      </span>
    );
  }
  function tree(obj: unknown, path: (string | number)[]): ReactNode {
    return Object.entries(record(obj)).map(([name, val]) => {
      const next = [...path, Array.isArray(obj) ? Number(name) : name];
      return (
        <div key={name} className="ml-2 border-l border-border pl-2 break-all">
          {field(next, val)}{" "}
          {val && typeof val === "object" ? (
            Array.isArray(val) ? (
              <>
                [{val.length}]{val.length ? tree(val[0], [...next, 0]) : null}
              </>
            ) : (
              tree(val, next)
            )
          ) : (
            <span className="text-xs text-muted">{String(val)}</span>
          )}
        </div>
      );
    });
  }
  return (
    <div className="space-y-2">
      <div className="flex gap-3 text-xs">
        {(["schema", "table", "json"] as const).map((key) => (
          <button
            type="button"
            key={key}
            className="cursor-pointer aria-pressed:border-b aria-pressed:text-primary"
            aria-pressed={view === key}
            onClick={() => setView(key)}
          >
            {t(`workflows.editor.${key}`)}
          </button>
        ))}
      </div>
      {view === "json" ? (
        <pre className="overflow-auto text-xs">{JSON.stringify(json, null, 2)}</pre>
      ) : view === "schema" ? (
        tree(value, [])
      ) : (
        <div className="overflow-x-auto">
          <table className="text-left text-xs">
            <thead>
              <tr>
                <th>#</th>
                {fields.map((k) => (
                  <th key={k} className="px-2">
                    {k}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((item, i) => (
                <tr key={start + i} className="border-t border-border">
                  <td>{start + i + 1}</td>
                  {fields.map((k) => (
                    <td key={k} className="max-w-56 truncate px-2 py-1">
                      {field(collection ? [collection[0], start + i, k] : [k], record(item)[k])}{" "}
                      {JSON.stringify(record(item)[k])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 50 && view !== "schema" ? (
        <div className="flex justify-between text-xs">
          <button type="button" disabled={!page} onClick={() => setPage(page - 1)}>
            {t("workflows.editor.previous")}
          </button>
          {start + 1}–{start + items.length} / {rows.length}
          <button
            type="button"
            disabled={start + items.length >= rows.length}
            onClick={() => setPage(page + 1)}
          >
            {t("workflows.editor.next")}
          </button>
        </div>
      ) : null}
    </div>
  );
}
function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object"
    ? (value as Record<string, unknown>)
    : { value };
}
