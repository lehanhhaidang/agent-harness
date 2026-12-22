"use client";

import "@xyflow/react/dist/style.css";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Background, Controls, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  listWorkflowRunsOptions,
  stopWorkflowRunMutation,
  useApiErrorText,
  type WorkflowRunResponse,
  type WorkflowRunStatus,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import { Badge, type BadgeTone, Button, cx, FormError, ListCard, PageHeader } from "@/shared/ui";

import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";

import { type Graph, toFlow, withCatalog } from "./graph";
import { FIT_PADDING } from "./viewport";
import { CanvasViewProvider } from "./canvas-context";
import { edgeStatuses, stepStatuses } from "./canvas-run";
import { FlowEdge } from "./flow-edge";
import { NodeCard } from "./node-card";
import { NodeRunDetails, useRun } from "./run-panel";
import { useWorkflow } from "./workflow-queries";

const NODE_TYPES = { step: NodeCard };
const EDGE_TYPES = { flow: FlowEdge };
const RUNS_POLL_MS = 5000;
const TONES: Record<WorkflowRunStatus, BadgeTone> = {
  succeeded: "success",
  failed: "danger",
  waiting: "warning",
  running: "warning",
  queued: "neutral",
  stopped: "neutral",
};

/** A workflow's runs; opening one draws it on its own version's canvas (spec P4-06, item 7). */
export function WorkflowRunsPage({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const router = useRouter();
  const chosen = useSearchParams().get("run");
  const workflow = useWorkflow(workflowId);
  const runs = useQuery({
    ...listWorkflowRunsOptions({ path: { workflow_id: workflowId } }),
    refetchInterval: RUNS_POLL_MS,
  });
  return (
    <>
      <PageHeader
        title={t("workflows.runsOf", { name: workflow.data?.name ?? "" })}
        actions={
          <Link href={ROUTES.workflow(workflowId)} className="text-sm text-primary hover:underline">
            {t("workflows.backToCanvas")}
          </Link>
        }
      />
      <FormError>{runs.isError ? errorText(runs.error) : null}</FormError>
      {chosen ? <RunView runId={chosen} /> : null}
      {runs.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("workflows.noRuns")}</p>
      ) : null}
      {runs.data?.length ? (
        <ListCard>
          {runs.data.map((run) => (
            <button
              key={run.id}
              type="button"
              onClick={() => router.push(`/workflows/${workflowId}/runs?run=${run.id}`)}
              aria-current={run.id === chosen || undefined}
              className={cx(
                "flex cursor-pointer flex-wrap items-center justify-between gap-3 px-4 py-3 text-left text-sm hover:bg-foreground/4",
                run.id === chosen && "bg-primary/8",
              )}
            >
              <span className="flex items-center gap-2">
                <Badge tone={TONES[run.status] ?? "neutral"}>
                  {t(`workflows.states.${run.status}`)}
                </Badge>
                {t(`workflows.triggers.${run.trigger}`)}
                {run.version ? <span className="text-xs text-muted">v{run.version}</span> : null}
              </span>
              <span className="text-xs text-muted tabular-nums">
                {format.dateTime(run.created_at)} · {t("workflows.took", { ms: run.working_ms })}
              </span>
            </button>
          ))}
        </ListCard>
      ) : null}
    </>
  );
}

function RunView({ runId }: { runId: string }) {
  const run = useRun(runId);
  if (!run.data) return null;
  return (
    <ReactFlowProvider>
      <RunCanvas run={run.data} />
    </ReactFlowProvider>
  );
}

function RunCanvas({ run }: { run: WorkflowRunResponse }) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState<string | null>(null);
  const colorMode = useCanvasColorMode();
  const graph = useWorkflowCatalog(run);
  const flow = toFlow(graph);
  const view = { steps: stepStatuses(graph, run, {}), edges: edgeStatuses(graph, run) };
  const nodes = flow.nodes.map((node) => ({
    ...node,
    draggable: false,
  }));
  const open = ["queued", "running", "waiting"].includes(run.status);
  return (
    <div className="flex flex-col gap-3 rounded-panel border border-border bg-surface p-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Badge tone={TONES[run.status] ?? "neutral"}>{t(`workflows.states.${run.status}`)}</Badge>
        {run.error_code ? (
          <span className="text-danger">
            {run.error_code}: {run.error_message}
          </span>
        ) : null}
        {open ? <StopButton runId={run.id} /> : null}
      </div>
      <div className="flex h-[28rem] gap-3">
        <div className="min-w-0 flex-1 rounded-control border border-border">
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
              onNodeClick={(_, node) => setSelected(node.id)}
              fitView
              fitViewOptions={{ maxZoom: 1, padding: FIT_PADDING }}
            >
              <Background gap={20} />
              <Controls showInteractive={false} />
            </ReactFlow>
          </CanvasViewProvider>
        </div>
        <aside className="w-80 shrink-0 overflow-y-auto">
          {selected ? (
            <NodeRunDetails run={run} nodeKey={selected} />
          ) : (
            <p className="text-sm text-muted">{t("workflows.pickNode")}</p>
          )}
        </aside>
      </div>
    </div>
  );
}

/** The run's own graph, with the catalog's ports and groups once the workflow is loaded. */
function useWorkflowCatalog(run: WorkflowRunResponse): Graph {
  const workflow = useWorkflow(run.workflow_id);
  const graph = run.graph as Graph;
  return workflow.data ? withCatalog(graph, workflow.data.catalog) : graph;
}

function StopButton({ runId }: { runId: string }) {
  const { t } = useTranslation();
  const stop = useStopRun();
  return (
    <Button
      variant="danger"
      disabled={stop.isPending}
      onClick={() => stop.mutate({ path: { run_id: runId } })}
    >
      {t("workflows.stop")}
    </Button>
  );
}

function useStopRun() {
  return useMutation(stopWorkflowRunMutation());
}
