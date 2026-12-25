"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useReactFlow } from "@xyflow/react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { type KeyboardEvent, type PointerEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  listWorkflowRunsOptions,
  stopWorkflowRunMutation,
  useApiErrorText,
  type WorkflowNodeStateResponse,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { Badge, Button, CompactSelect, cx, IconButton } from "@/shared/ui";

import { mainRun, runsOf, stepResults } from "./canvas-run";
import { WorkflowReconciliation } from "./control-settings";
import type { Graph, GraphNode } from "./graph";
import { ICONS } from "./node-card";
import { ItemPicker } from "./item-picker";
import { cardSize } from "./node-size";
import { useRunErrorText } from "./problem-text";
import { isOpen, runsPollMs, useNodeRun, useRunSnapshot, useRunState } from "./run-data";
import { RUN_TONES } from "./run-tones";
import { StepData } from "./step-data";

type RunLogProps = {
  workflowId: string;
  runId: string | null;
  /** The canvas's graph, for a step's catalog definition. */
  graph: Graph;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRun: (id: string) => void;
  /** Opens a step's inspector. */
  onOpenStep: (key: string) => void;
};

/** The run on screen: its bar at the bottom of the editor, and every step with its data when opened. */
export function RunLog({ open, onOpenChange, ...props }: RunLogProps) {
  const { t } = useTranslation();
  const { workflowId, runId, onRun } = props;
  const format = useFormat();
  const errorText = useApiErrorText();
  const runErrorText = useRunErrorText();
  const { height, handle } = useHeight();
  const runs = useQuery({
    ...listWorkflowRunsOptions({ path: { workflow_id: workflowId } }),
    refetchInterval: ({ state }) => (runId ? runsPollMs(state.data) : false),
  });
  const { data: run } = useRunState(runId);
  const stop = useMutation(stopWorkflowRunMutation());
  const label = t(open ? "workflows.canvas.log.hide" : "workflows.canvas.log.show");
  return (
    <section
      aria-label={t("workflows.canvas.log.title")}
      className="relative flex shrink-0 flex-col border-t border-border bg-surface"
    >
      {open ? (
        <div
          {...handle}
          aria-label={t("workflows.canvas.log.resize")}
          className="absolute inset-x-0 -top-1 z-10 h-2 cursor-row-resize touch-none hover:bg-primary/30 focus-visible:bg-primary/30"
        />
      ) : null}
      <div className="flex items-center gap-2 overflow-x-scroll px-3 py-1.5 text-xs whitespace-nowrap">
        <IconButton
          size="sm"
          side="top"
          label={label}
          aria-expanded={open}
          onClick={() => onOpenChange(!open)}
        >
          {open ? (
            <ChevronDown size={16} aria-hidden="true" />
          ) : (
            <ChevronUp size={16} aria-hidden="true" />
          )}
        </IconButton>
        <h2 className="text-sm font-medium max-sm:sr-only">{t("workflows.canvas.log.title")}</h2>
        {runs.data?.length ? (
          <CompactSelect
            className="w-44 shrink-0"
            label={t("workflows.editor.history")}
            value={runId ?? ""}
            onChange={(event) => onRun(event.target.value)}
          >
            {runs.data.map((item) => (
              <option key={item.id} value={item.id}>
                {format.dateTime(item.created_at)}
              </option>
            ))}
          </CompactSelect>
        ) : null}
        {run ? (
          <Badge tone={RUN_TONES[run.status]}>{t(`workflows.states.${run.status}`)}</Badge>
        ) : null}
        {run?.error_code ? (
          <span className="text-danger">{runErrorText({ code: run.error_code })}</span>
        ) : null}
        {run && runId && isOpen(run.status) ? (
          <Button
            size="sm"
            variant="danger"
            disabled={stop.isPending || (stop.isSuccess && stop.variables.path.run_id === runId)}
            onClick={() => stop.mutate({ path: { run_id: runId } })}
          >
            {t("workflows.stop")}
          </Button>
        ) : null}
        {stop.isError ? (
          <p role="alert" className="text-danger">
            {errorText(stop.error)}
          </p>
        ) : null}
        <WorkflowReconciliation workflowId={workflowId} />
      </div>
      {open ? (
        <div style={{ height }} className="min-h-0 border-t border-border">
          <LogBody key={runId} {...props} />
        </div>
      ) : null}
    </section>
  );
}

const MIN_HEIGHT = 140;
const KEY_STEP = 24;

/** The panel's height, changed by dragging its top edge or with the arrow keys on it. */
function useHeight() {
  const [height, setHeight] = useState(280);
  const [drag, setDrag] = useState<{ y: number; height: number } | null>(null);
  const resize = (next: number) =>
    setHeight(Math.round(Math.min(Math.max(next, MIN_HEIGHT), window.innerHeight * 0.6)));
  return {
    height,
    handle: {
      role: "separator",
      tabIndex: 0,
      "aria-orientation": "horizontal" as const,
      "aria-valuenow": height,
      "aria-valuemin": MIN_HEIGHT,
      onPointerDown: (event: PointerEvent<HTMLElement>) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        setDrag({ y: event.clientY, height });
      },
      onPointerMove: (event: PointerEvent<HTMLElement>) => {
        if (drag) resize(drag.height + drag.y - event.clientY);
      },
      onPointerUp: () => setDrag(null),
      onPointerCancel: () => setDrag(null),
      onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
        if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
        event.preventDefault();
        resize(height + (event.key === "ArrowUp" ? KEY_STEP : -KEY_STEP));
      },
    },
  };
}

type LogBodyProps = Omit<RunLogProps, "open" | "onOpenChange" | "onRun">;

function LogBody({ workflowId, runId, graph, onOpenStep }: LogBodyProps) {
  const { t } = useTranslation();
  const { getInternalNode, setCenter, getZoom } = useReactFlow();
  const state = useRunState(runId);
  const snapshot = useRunSnapshot(runId);
  const [picked, setPicked] = useState<string | null>(null);
  const [part, setPart] = useState<"input" | "output">("output");
  /** The item or round looked at, for a step inside a container. */
  const [pass, setPass] = useState<string | null>(null);
  const all = state.data?.nodes;
  const steps = Array.from(stepResults(all), ([key, step]) => ({ ...step, key }));
  if (runId === null) return <Empty>{t("workflows.canvas.log.empty")}</Empty>;
  if (!all?.length) return <Empty>{t("workflows.canvas.log.waiting")}</Empty>;

  // Until the admin picks a step, show the one that failed, or the last one once the run is over.
  const latest = steps
    .filter((step) => step.finished_at)
    .toSorted((a, b) => (at(a.finished_at) ?? 0) - (at(b.finished_at) ?? 0))
    .at(-1);
  const key =
    picked ??
    steps.find((step) => step.status === "failed")?.key ??
    (state.data && isOpen(state.data.status) ? null : latest?.key) ??
    null;
  const node =
    graph.nodes.find((item) => item.key === key) ??
    snapshot.data?.graph.nodes.find((item) => item.key === key);
  const pick = (next: string) => {
    setPicked(next);
    setPass(null);
    const at = getInternalNode(next)?.internals.positionAbsolute;
    const step = graph.nodes.find((item) => item.key === next);
    if (!at || !step) return;
    const { width, height } = cardSize(step);
    void setCenter(at.x + width / 2, at.y + height / 2, { zoom: getZoom() });
  };
  const runs = key === null ? [] : runsOf(all, key);
  const runKey = (runs.find((run) => run.key === pass) ?? mainRun(runs))?.key ?? key ?? "";
  return (
    <div className="flex h-full max-md:flex-col">
      <StepList steps={steps} nodes={snapshot.data?.graph.nodes ?? []} picked={key} onPick={pick} />
      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto">
        {node ? (
          <>
            <div className="sticky top-0 z-10 flex items-center gap-4 border-b border-border bg-surface px-4 text-sm">
              <h3 className="min-w-0 truncate font-semibold">
                {node.title || t(`workflows.nodes.${node.type}`)}
              </h3>
              {(["input", "output"] as const).map((name) => (
                <button
                  key={name}
                  type="button"
                  aria-pressed={name === part}
                  onClick={() => setPart(name)}
                  className="-mb-px cursor-pointer border-b-2 border-transparent py-1.5 font-medium text-muted hover:text-foreground aria-pressed:border-primary aria-pressed:text-foreground"
                >
                  {t(`workflows.editor.${name}`)}
                </button>
              ))}
              <ItemPicker {...{ graph, runs }} value={runKey} onChange={setPass} />
              {graph.nodes.some((item) => item.key === node.key) ? (
                <Button
                  size="sm"
                  variant="ghost"
                  className="ml-auto"
                  onClick={() => onOpenStep(node.key)}
                >
                  {t("workflows.canvas.log.openStep")}
                </Button>
              ) : null}
            </div>
            <PickedStep
              key={`${runKey}:${part}`}
              {...{ node, runKey, part, workflowId, runId, run: snapshot.data }}
              steps={all}
            />
          </>
        ) : (
          <Empty>{t("workflows.canvas.log.pick")}</Empty>
        )}
      </div>
    </div>
  );
}

function Empty({ children }: { children: string }) {
  return <p className="p-4 text-sm text-muted">{children}</p>;
}

type PickedStepProps = {
  node: GraphNode;
  runKey: string;
  part: "input" | "output";
  workflowId: string;
  runId: string;
  steps: WorkflowNodeStateResponse[];
  run: ReturnType<typeof useRunSnapshot>["data"];
};

function PickedStep({ runKey, ...props }: PickedStepProps) {
  const errorText = useApiErrorText();
  const { data, error } = useNodeRun(props.runId, runKey, props.steps);
  if (error)
    return (
      <p role="alert" className="p-4 text-sm text-danger">
        {errorText(error)}
      </p>
    );
  // Pinning belongs to the inspector, which knows whether the step changed since.
  return <StepData {...props} current={data} canPin={false} />;
}

const at = (time: string | null) => (time ? Date.parse(time) : null);

function StepList({
  steps,
  nodes,
  picked,
  onPick,
}: {
  steps: WorkflowNodeStateResponse[];
  nodes: GraphNode[];
  picked: string | null;
  onPick: (key: string) => void;
}) {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const byKey = new Map(nodes.map((node) => [node.key, node]));
  const nameOf = (key: string) => {
    const node = byKey.get(key);
    return node ? node.title || t(`workflows.nodes.${node.type}`) : key;
  };
  const wanted = search.trim().toLowerCase();
  const shown = steps
    .filter(
      (step) =>
        (!status || step.status === status) &&
        `${nameOf(step.key)} ${step.key}`.toLowerCase().includes(wanted),
    )
    .toSorted((a, b) => (at(a.started_at) ?? Infinity) - (at(b.started_at) ?? Infinity) || 0);
  const starts = steps.flatMap((step) => at(step.started_at) ?? []);
  const from = Math.min(...starts);
  const span = Math.max(1, ...steps.map((step) => (at(step.finished_at) ?? from) - from));
  return (
    <div className="flex min-h-0 shrink-0 flex-col border-border max-md:max-h-1/2 max-md:border-b md:w-96 md:border-r">
      <div className="flex gap-2 p-2">
        <input
          className="h-7 min-w-0 flex-1 rounded-control border border-border bg-surface px-2 text-xs placeholder:text-muted"
          value={search}
          aria-label={t("workflows.editor.searchLog")}
          placeholder={t("workflows.editor.searchLog")}
          onChange={(event) => setSearch(event.target.value)}
        />
        <CompactSelect
          className="w-32 shrink-0"
          label={t("workflows.canvas.filterByState")}
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          <option value="">{t("workflows.editor.all")}</option>
          {(["running", "succeeded", "failed", "skipped", "stopped", "waiting"] as const).map(
            (name) => (
              <option key={name} value={name}>
                {t(`workflows.states.${name}`)}
              </option>
            ),
          )}
        </CompactSelect>
      </div>
      {shown.length ? null : <Empty>{t("workflows.canvas.log.noMatch")}</Empty>}
      <ul aria-label={t("workflows.canvas.log.steps")} className="min-h-0 overflow-y-auto">
        {shown.map((step) => (
          <li key={step.key}>
            <StepRow
              step={step}
              name={nameOf(step.key)}
              kind={byKey.get(step.key)?.type}
              inside={Boolean(byKey.get(step.key)?.parent)}
              picked={step.key === picked}
              from={from}
              span={span}
              onPick={() => onPick(step.key)}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The step shown at first may be below the fold. */
function showRow(row: HTMLButtonElement | null) {
  row?.scrollIntoView?.({ block: "nearest" });
}

type StepRowProps = {
  step: WorkflowNodeStateResponse;
  name: string;
  kind?: GraphNode["type"];
  /** It sits in a container. */
  inside: boolean;
  picked: boolean;
  /** When the run's first step started, and how long until its last step ended (ms). */
  from: number;
  span: number;
  onPick: () => void;
};

function StepRow({ step, name, kind, inside, picked, from, span, onPick }: StepRowProps) {
  const { t } = useTranslation();
  const Icon = kind ? ICONS[kind] : null;
  const started = at(step.started_at);
  const finished = at(step.finished_at);
  const took = started !== null && finished !== null ? Math.max(0, finished - started) : null;
  const items = Object.values(step.items).reduce((sum, count) => sum + count, 0);
  const notes = [
    step.finished_at && step.status === "succeeded"
      ? t("workflows.canvas.items", { count: items })
      : null,
    step.attempts > 1 ? t("workflows.canvas.log.attempts", { count: step.attempts }) : null,
    took === null ? null : t("workflows.took", { ms: took }),
  ].filter(Boolean);
  return (
    <button
      type="button"
      ref={picked ? showRow : undefined}
      aria-current={picked || undefined}
      onClick={onPick}
      className={cx(
        "flex w-full cursor-pointer flex-col gap-1 py-1.5 pr-3 text-left",
        inside ? "pl-8" : "pl-3",
        picked ? "bg-primary/8" : "hover:bg-foreground/4",
      )}
    >
      <span className="flex w-full items-center gap-2 text-sm">
        {Icon ? <Icon size={14} aria-hidden="true" className="shrink-0 text-muted" /> : null}
        <span className="min-w-0 flex-1 truncate">{name}</span>
        <Badge tone={RUN_TONES[step.status]}>{t(`workflows.states.${step.status}`)}</Badge>
      </span>
      <span className="flex w-full items-center gap-2 text-xs text-muted tabular-nums">
        <span aria-hidden="true" className="relative h-1 flex-1 rounded-full bg-foreground/6">
          {started !== null && took !== null ? (
            <span
              className={cx(
                "absolute h-1 min-w-1 rounded-full",
                step.status === "failed" ? "bg-danger" : "bg-primary/60",
              )}
              style={{
                left: `${Math.min(98, ((started - from) / span) * 100)}%`,
                width: `${(took / span) * 100}%`,
              }}
            />
          ) : null}
        </span>
        <span className="shrink-0">{notes.join(" · ")}</span>
      </span>
    </button>
  );
}
