"use client";

import { useQuery } from "@tanstack/react-query";
import { Maximize2, Minimize2, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiErrorCode, listWorkflowAttemptsOptions, useApiErrorText } from "@/shared/api";
import { CompactSelect, cx, IconButton } from "@/shared/ui";

import { mainRun, outdated, runsOf } from "./canvas-run";
import type { Graph, GraphNode } from "./graph";
import { ItemPicker } from "./item-picker";
import { isOpen, useNodeRun, useRunSnapshot, useRunState } from "./run-data";
import { RunDialog } from "./run-panel";
import { StepData } from "./step-data";

type Props = {
  workflowId: string;
  runId: string | null;
  onRun: (id: string) => void;
  node: GraphNode;
  graph: Graph;
  disabled: boolean;
  revision: string;
  expanded: boolean;
  onExpand?: (value: boolean) => void;
  close: () => void;
  children: ReactNode;
};
const ATTEMPTS_POLL_MS = 1500;

/** The selected step: what it received, its settings, and what it gave. */
export function Inspector(props: Props) {
  const { t } = useTranslation();
  const [tab, setTab] = useState("parameters");
  const { expanded, children, node, close, runId } = props;
  const errorText = useApiErrorText();
  const state = useRunState(runId);
  const started = useRunSnapshot(runId);
  const steps = state.data?.nodes;
  /** Inside a container a step has one run per item or round. */
  const runs = runsOf(steps, node.key);
  const [picked, setPicked] = useState<{ runId: string | null; key: string }>();
  const reached =
    (picked?.runId === runId ? runs.find((run) => run.key === picked?.key) : undefined) ??
    mainRun(runs);
  const runKey = reached?.key ?? node.key;
  const nodeRun = useNodeRun(runId, runKey, steps);
  const runError = state.error ?? started.error ?? nodeRun.error;
  const run = runError ? undefined : started.data;
  const attempts = useQuery({
    ...listWorkflowAttemptsOptions({ path: { run_id: runId ?? "" } }),
    enabled: !!runId,
    // Attempts only change while this step is still going, or may still be reached.
    refetchInterval: ({ state: { data, status } }) => {
      if (status === "error") return false;
      if (!reached?.finished_at)
        return state.data && isOpen(state.data.status) ? ATTEMPTS_POLL_MS : false;
      const known = data?.filter((a) => a.key === runKey) ?? [];
      const behind = known.length < reached.attempts || known.some((a) => !a.finished_at);
      return behind && known.length > 0 ? ATTEMPTS_POLL_MS : false;
    },
  });
  const choices = !run ? [] : (attempts.data?.filter((a) => a.key === runKey) ?? []);
  const scope = JSON.stringify([runId, runKey]);
  const [selection, setSelection] = useState<{ scope: string; attempt?: number }>({ scope });
  if (selection.scope !== scope) setSelection({ scope });
  const number = selection.scope === scope ? selection.attempt : undefined;
  const setNumber = (attempt: number) => setSelection({ scope, attempt });
  const attempt = choices.find((a) => a.attempt === number) ?? choices.at(-1);
  const current = attempt ?? (run ? nodeRun.data : undefined);
  const [jump, setJump] = useState<{
    revision: number;
    scope: string;
    index: number;
    field?: (string | number)[];
  }>();
  const attemptScope = scope + String(attempt?.attempt);
  const snapshot = run?.graph.nodes.find((n) => n.key === node.key);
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
  const stale = run && outdated(props.graph, run.graph).has(node.key);
  const canPin =
    !!runId &&
    !node.parent &&
    run !== undefined &&
    !props.disabled &&
    !stale &&
    reached?.status === "succeeded" &&
    attempt?.attempt === reached.attempts &&
    attempts.isSuccess;

  const previous = new Set(
    props.graph.edges.filter((edge) => edge.target === node.key).map((edge) => edge.source),
  );
  const runPrevious = props.graph.nodes
    .filter((step) => previous.has(step.key) && step.type !== "start")
    .map((step) => (
      <RunDialog
        key={step.key}
        target={step.key}
        revision={props.revision}
        graph={props.graph}
        workflowId={props.workflowId}
        disabled={props.disabled}
        onStarted={props.onRun}
      >
        {t("workflows.canvas.runPrevious", {
          step: step.title || t(`workflows.nodes.${step.type}`),
        })}
      </RunDialog>
    ));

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
        {node.type === "start" ? null : (
          <RunDialog
            target={node.key}
            revision={props.revision}
            graph={props.graph}
            workflowId={props.workflowId}
            disabled={props.disabled}
            onStarted={props.onRun}
          >
            {t("workflows.editor.node")}
          </RunDialog>
        )}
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
        <div className={cx("flex shrink-0 gap-4", expanded && "lg:hidden")}>
          {(["input", "parameters", "output"] as const).map((key) => (
            <button
              type="button"
              aria-pressed={key === tab}
              className="-mb-px cursor-pointer border-b-2 border-transparent py-2 font-medium whitespace-nowrap text-muted hover:text-foreground aria-pressed:border-primary aria-pressed:text-foreground"
              key={key}
              onClick={() => setTab(key)}
            >
              {t(`workflows.editor.${key}`)}
            </button>
          ))}
        </div>
        <ItemPicker
          className="my-1.5"
          graph={props.graph}
          runs={runs}
          value={runKey}
          onChange={(key) => setPicked({ runId, key })}
        />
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
              "min-w-0 overflow-y-auto border-r border-border last:border-r-0",
              tab !== part && "hidden",
              expanded && "lg:block",
            )}
          >
            {part === "parameters" ? (
              children
            ) : !expired ? (
              <StepData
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
                node={node}
                workflowId={props.workflowId}
                runId={runId}
                run={run}
                steps={steps}
                current={current}
                canPin={canPin}
                runPrevious={runPrevious}
                part={part}
              />
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}
