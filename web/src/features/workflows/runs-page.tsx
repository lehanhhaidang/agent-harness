"use client";

import "@xyflow/react/dist/style.css";

import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Background, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  listWorkflowRunsOptions,
  stopWorkflowRunMutation,
  useApiErrorText,
  type WorkflowResponse,
  type WorkflowRunResponse,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import { Badge, Button, cx, FormError, PanelSkeleton } from "@/shared/ui";

import { CanvasViewProvider } from "./canvas-context";
import { CanvasControls } from "./canvas-controls";
import { edgeStatuses, mainRun, runsOf, stepStatuses } from "./canvas-run";
import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";
import { FlowEdge } from "./flow-edge";
import { type Graph, toFlow, withCatalog } from "./graph";
import { ItemPicker } from "./item-picker";
import { StepNode } from "./container-card";
import { useRunErrorText } from "./problem-text";
import { isOpen, runsPollMs, useRunState } from "./run-data";
import { RUN_TONES } from "./run-tones";
import { type RunFilter, RunFilters } from "./run-filters";
import { NodeRunDetails, useRun } from "./run-panel";
import { FIT_PADDING, MIN_ZOOM } from "./viewport";
import { WorkflowHeader } from "./workflow-header";
import { useWorkflow } from "./workflow-queries";

const NODE_TYPES = { step: StepNode };
const EDGE_TYPES = { flow: FlowEdge };

/** A workflow's runs beside the one on screen, drawn on its own version's canvas (spec P4-06, item 7). */
export function WorkflowRunsPage({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const workflow = useWorkflow(workflowId);
  if (workflow.isError)
    return (
      <div className="p-6">
        <FormError>{errorText(workflow.error)}</FormError>
      </div>
    );
  if (!workflow.data)
    return (
      <div className="p-6">
        <PanelSkeleton label={t("common.loading")} />
      </div>
    );
  return <Runs workflow={workflow.data} />;
}

function Runs({ workflow }: { workflow: WorkflowResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const chosen = useSearchParams().get("run");
  const [filter, setFilter] = useState<RunFilter>({});
  const filtered = Object.values(filter).some(Boolean);
  const runs = useQuery({
    ...listWorkflowRunsOptions({ path: { workflow_id: workflow.id }, query: filter }),
    placeholderData: keepPreviousData,
    staleTime: 0,
    refetchInterval: ({ state }) => runsPollMs(state.data),
  });
  const runId = chosen ?? runs.data?.[0]?.id;
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <WorkflowHeader workflow={workflow} tab="runs" />
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <nav
          aria-label={t("workflows.runs")}
          className="flex max-h-64 shrink-0 flex-col overflow-y-auto border-b border-border bg-surface md:max-h-none md:w-72 md:border-r md:border-b-0"
        >
          <RunFilters
            value={filter}
            errors={(runs.data ?? []).flatMap((run) => run.error_code ?? [])}
            onChange={setFilter}
          />
          {runs.isError ? (
            <div className="p-4">
              <FormError>{errorText(runs.error)}</FormError>
            </div>
          ) : null}
          {runs.data?.length === 0 ? (
            <p className="p-4 text-sm text-muted">
              {t(filtered ? "workflows.history.noMatch" : "workflows.noRuns")}
            </p>
          ) : null}
          {runs.data?.map((run) => (
            <RunRow key={run.id} run={run} workflowId={workflow.id} active={run.id === runId} />
          ))}
        </nav>
        {runId ? <RunView key={runId} runId={runId} workflow={workflow} /> : null}
      </div>
    </div>
  );
}

type RunRowProps = {
  run: Pick<
    WorkflowRunResponse,
    | "id"
    | "status"
    | "trigger"
    | "version"
    | "created_at"
    | "working_ms"
    | "error_code"
    | "input_tokens"
    | "output_tokens"
  >;
  workflowId: string;
  active: boolean;
};

function RunRow({ run, workflowId, active }: RunRowProps) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useRunErrorText();
  const tokens = run.input_tokens + run.output_tokens;
  return (
    <Link
      href={ROUTES.workflowRuns(workflowId, run.id)}
      aria-current={active || undefined}
      className={cx(
        "flex flex-col gap-1.5 border-b border-border px-4 py-3 text-sm",
        active ? "bg-primary/8" : "hover:bg-foreground/4",
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="tabular-nums">{format.dateTime(run.created_at)}</span>
        <Badge tone={RUN_TONES[run.status]}>{t(`workflows.states.${run.status}`)}</Badge>
      </span>
      <span className="text-xs text-muted tabular-nums">
        {t(`workflows.triggers.${run.trigger}`)}
        {run.version ? ` · v${run.version}` : null}
        {run.status === "skipped" ? null : ` · ${t("workflows.took", { ms: run.working_ms })}`}
        {tokens ? ` · ${t("workflows.history.tokens", { count: tokens })}` : null}
      </span>
      {run.error_code ? (
        <span className="line-clamp-2 text-xs text-muted">
          {errorText({ code: run.error_code })}
        </span>
      ) : null}
    </Link>
  );
}

function RunView({ runId, workflow }: { runId: string; workflow: WorkflowResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const run = useRun(runId);
  if (!run.data)
    return (
      <div className="flex-1 p-6">
        {run.isError ? (
          <FormError>{errorText(run.error)}</FormError>
        ) : (
          <PanelSkeleton label={t("common.loading")} />
        )}
      </div>
    );
  return (
    <ReactFlowProvider>
      <RunCanvas run={run.data} workflow={workflow} />
    </ReactFlowProvider>
  );
}

function RunCanvas({ run, workflow }: { run: WorkflowRunResponse; workflow: WorkflowResponse }) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState<string | null>(null);
  const colorMode = useCanvasColorMode();
  const graph = withCatalog(run.graph as Graph, workflow.catalog);
  const flow = toFlow(graph);
  const steps = useRunState(run.id).data?.nodes;
  const view = { steps: stepStatuses(graph, steps, {}), edges: edgeStatuses(graph, steps) };
  const nodes = flow.nodes.map((node) => ({ ...node, selected: node.id === selected }));
  const step = graph.nodes.find((node) => node.key === selected);
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <RunProblem run={run} />
      {run.called_by ? <CalledBy call={run.called_by} /> : null}
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <div className="min-h-0 min-w-0 flex-1">
          <CanvasViewProvider value={view}>
            <ReactFlow
              forceColorMode={colorMode}
              style={EDGE_COLORS}
              defaultEdgeOptions={EDGE_OPTIONS}
              nodes={nodes}
              edges={flow.edges}
              nodeTypes={NODE_TYPES}
              edgeTypes={EDGE_TYPES}
              nodesConnectable={false}
              nodesDraggable={false}
              onNodeClick={(_, node) => setSelected(node.id)}
              onPaneClick={() => setSelected(null)}
              minZoom={MIN_ZOOM}
              fitView
              fitViewOptions={{ maxZoom: 1, padding: FIT_PADDING }}
            >
              <Background gap={20} />
              <CanvasControls />
            </ReactFlow>
          </CanvasViewProvider>
        </div>
        <aside
          aria-label={t("workflows.canvas.runDetails")}
          className="flex max-h-[45%] shrink-0 flex-col gap-4 overflow-y-auto border-t border-border bg-surface p-4 md:max-h-none md:w-80 md:border-t-0 md:border-l"
        >
          {step ? (
            <>
              <h2 className="text-sm font-semibold">
                {step.title || t(`workflows.nodes.${step.type}`)}
              </h2>
              <StepRunDetails key={step.key} run={run} graph={graph} stepKey={step.key} />
            </>
          ) : (
            <p className="text-sm text-muted">{t("workflows.pickNode")}</p>
          )}
        </aside>
      </div>
    </div>
  );
}

/** What a step did; one inside a container ran once per item or round, so it also offers which to look at. */
function StepRunDetails(props: { run: WorkflowRunResponse; graph: Graph; stepKey: string }) {
  const { run, graph, stepKey } = props;
  const [picked, setPicked] = useState<string | null>(null);
  const runs = runsOf(useRunState(run.id).data?.nodes, stepKey);
  const shown = picked ?? mainRun(runs)?.key ?? stepKey;
  return (
    <>
      <ItemPicker graph={graph} runs={runs} value={shown} onChange={setPicked} />
      <NodeRunDetails run={run} nodeKey={shown} />
    </>
  );
}

/** The agent that started the run, and the chat it was in when admins can open it. */
function CalledBy({ call }: { call: NonNullable<WorkflowRunResponse["called_by"]> }) {
  const { t } = useTranslation();
  const link = "font-medium text-primary hover:underline";
  return (
    <p className="flex shrink-0 flex-wrap gap-x-3 border-b border-border bg-surface px-4 py-2 text-sm text-muted">
      <span>{t("workflows.calledBy", { agent: call.agent_name })}</span>
      <Link href={ROUTES.agent(call.agent_id)} className={link}>
        {t("workflows.openAgent")}
      </Link>
      {call.chat_agent_id && call.conversation_id ? (
        <Link
          href={ROUTES.agentConversations(call.chat_agent_id, call.conversation_id)}
          className={link}
        >
          {t("workflows.openConversation")}
        </Link>
      ) : null}
    </p>
  );
}

/** Why the run failed, or the button that stops it while it is going; nothing for a run that ended well. */
function RunProblem({ run }: { run: WorkflowRunResponse }) {
  const { t } = useTranslation();
  const errorText = useRunErrorText();
  const stop = useMutation(stopWorkflowRunMutation());
  const open = isOpen(run.status);
  if (!open && !run.error_code) return null;
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-border bg-surface px-4 py-2 text-sm">
      {run.error_code ? (
        <p role="alert" className="text-danger">
          {errorText({ code: run.error_code })}
          {run.error_message ? (
            <span className="block text-xs text-muted">{run.error_message}</span>
          ) : null}
        </p>
      ) : null}
      {open ? (
        <Button
          variant="danger"
          disabled={stop.isPending}
          onClick={() => stop.mutate({ path: { run_id: run.id } })}
        >
          {t("workflows.stop")}
        </Button>
      ) : null}
      <FormError>{stop.isError ? errorText(stop.error) : null}</FormError>
    </div>
  );
}
