"use client";

import "@xyflow/react/dist/style.css";

import {
  addEdge,
  Background,
  type Connection,
  Controls,
  type Edge,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import { useCallback, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText, type WorkflowResponse } from "@/shared/api";
import { FormError, PanelSkeleton } from "@/shared/ui";

import {
  type FlowNode,
  fromFlow,
  type Graph,
  type GraphNode,
  newKey,
  type NodeKind,
  palette,
  withCatalog,
  type PaletteGroup,
  STARTER_SETTINGS,
  toFlow,
} from "./graph";
import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";
import { ICONS, NodeCard, type NodeState } from "./node-card";
import { NodePanel } from "./node-panel";
import { useRunStates } from "./run-panel";
import { TopBar } from "./top-bar";
import { useAutosave } from "./use-autosave";
import { useWorkflowProblems } from "./use-workflow-problems";
import { useWorkflow } from "./workflow-queries";

const NODE_TYPES = { step: NodeCard };
const STEP_MIME = "application/x-workflow-step";
/** About half a step card, so a dropped step lands centred under the pointer. */
const DROP_OFFSET = { x: 88, y: 24 };

/** The workflow canvas (spec P4-06, items 2-6). */
export function WorkflowEditor({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const workflow = useWorkflow(workflowId);
  // Restoring a version replaces the draft the canvas holds: start the canvas again from it.
  const [revision, setRevision] = useState(0);
  if (workflow.isError) return <FormError>{errorText(workflow.error)}</FormError>;
  if (!workflow.data) return <PanelSkeleton label={t("common.loading")} />;
  if (
    workflow.data.draft.version !== 1 ||
    (workflow.data.draft as Graph).nodes.some(
      (n) => !workflow.data.catalog.some((d) => d.type === n.type && d.version === n.version),
    )
  )
    return (
      <div className="p-6">
        <FormError>{t("workflows.unavailable")}</FormError>
        <pre>{JSON.stringify(workflow.data.draft, null, 2)}</pre>
      </div>
    );
  return (
    <>
      <p className="m-6 rounded-panel border border-border bg-surface p-4 text-sm text-muted lg:hidden">
        {t("workflows.wideScreen")}
      </p>
      <div className="hidden h-dvh max-h-dvh min-h-0 shrink-0 flex-col overflow-hidden lg:flex">
        <ReactFlowProvider>
          <Editor
            key={revision}
            workflow={workflow.data}
            onRestored={() => setRevision((value) => value + 1)}
          />
        </ReactFlowProvider>
      </div>
    </>
  );
}

function Editor({ workflow, onRestored }: { workflow: WorkflowResponse; onRestored: () => void }) {
  // The canvas owns the draft once loaded; a restore remounts it (see `revision`).
  const [initial] = useState(() => toFlow(workflow.draft as Graph));
  const [nodes, setNodes, onNodesChange] = useNodesState<FlowNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const [selected, setSelected] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const draft = useMemo(() => fromFlow(nodes, edges), [nodes, edges]);
  const graph = useMemo(() => withCatalog(draft, workflow.catalog), [draft, workflow.catalog]);
  const { status, server, report } = useAutosave(workflow.id, draft);
  const problems = useWorkflowProblems(graph, server);
  const [checklistOpen, setChecklistOpen] = useState(false);
  const states = useRunStates(runId);

  const shown = nodes.map((item) => ({
    ...item,
    data: {
      ...item.data,
      state: states[item.id] as NodeState | undefined,
      problem: problems.marked.has(item.id),
    },
  }));
  const onConnect = useCallback(
    (connection: Connection) => setEdges((current) => addEdge(connection, current)),
    [setEdges],
  );
  /** No edge into Start, from a node to itself, or twice between the same handle and node. */
  const isValidConnection = (connection: Connection | Edge) =>
    connection.source !== connection.target &&
    nodes.find((item) => item.id === connection.target)?.data.node.type !== "start" &&
    !edges.some(
      (edge) =>
        edge.source === connection.source &&
        edge.target === connection.target &&
        (edge.sourceHandle ?? "out") === (connection.sourceHandle ?? "out"),
    );
  const { screenToFlowPosition, deleteElements } = useReactFlow();
  const colorMode = useCanvasColorMode();
  const addNode = (kind: NodeKind, at: { x: number; y: number }) => {
    const def = workflow.catalog
      .filter((d) => d.type === kind)
      .sort((a, b) => b.version - a.version)[0];
    if (!def || kind === "start") return;
    const key = newKey(
      kind,
      nodes.map((item) => item.id),
    );
    const node: GraphNode = {
      key,
      type: kind,
      version: def.version,
      title: "",
      position: { x: Math.round(at.x), y: Math.round(at.y) },
      settings: structuredClone(STARTER_SETTINGS[kind]),
    };
    setNodes((current) => [...current, ...toFlow({ nodes: [node], edges: [] }).nodes]);
    setSelected(key);
  };
  const updateNode = (key: string, change: Partial<GraphNode>) => {
    setNodes((current) =>
      current.map((item) =>
        item.id === key ? { ...item, data: { node: { ...item.data.node, ...change } } } : item,
      ),
    );
  };
  const current = graph.nodes.find((item) => item.key === selected);

  return (
    <>
      <TopBar
        workflow={workflow}
        graph={draft}
        status={status}
        problems={problems.all}
        checklistOpen={checklistOpen}
        onChecklistOpen={setChecklistOpen}
        onAttempt={problems.attempt}
        onReported={report}
        onSelect={setSelected}
        onRun={setRunId}
        onRestored={onRestored}
      />
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <Palette catalog={workflow.catalog} />
        <div
          className="min-w-0 flex-1"
          // The canvas does not take focus on its own: without this, a text setting keeps it and Delete
          // edits that text instead of deleting the selected step.
          onPointerDownCapture={() => {
            const active = document.activeElement;
            if (active instanceof HTMLElement && active.closest("aside")) active.blur();
          }}
        >
          <ReactFlow
            forceColorMode={colorMode}
            style={EDGE_COLORS}
            defaultEdgeOptions={EDGE_OPTIONS}
            nodes={shown}
            edges={edges}
            nodeTypes={NODE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            isValidConnection={isValidConnection}
            deleteKeyCode={["Backspace", "Delete"]}
            onNodesDelete={(deleted) => {
              if (deleted.some((item) => item.id === selected)) setSelected(null);
            }}
            onDragOver={(event) => {
              event.preventDefault();
              event.dataTransfer.dropEffect = "move";
            }}
            onDrop={(event) => {
              event.preventDefault();
              const kind = event.dataTransfer.getData(STEP_MIME) as NodeKind;
              if (!kind) return;
              const at = screenToFlowPosition({ x: event.clientX, y: event.clientY });
              // Land the step centred under the pointer, not by its top-left corner.
              addNode(kind, { x: at.x - DROP_OFFSET.x, y: at.y - DROP_OFFSET.y });
            }}
            onNodeClick={(_, item) => setSelected(item.id)}
            onPaneClick={() => setSelected(null)}
            snapToGrid
            snapGrid={[20, 20]}
            fitView
            fitViewOptions={{ maxZoom: 1, padding: 0.3 }}
          >
            <Background gap={20} />
            <MiniMap
              pannable
              zoomable
              position="top-right"
              style={{ width: 140, height: 90 }}
              className="max-xl:hidden"
            />
            <Controls />
          </ReactFlow>
        </div>
        {current ? (
          <NodePanel
            key={current.key}
            node={current}
            graph={graph}
            problems={problems.shownFor(current.key)}
            runId={runId}
            workflowId={workflow.id}
            onChange={(change) => updateNode(current.key, change)}
            onLeave={(setting) => problems.leave(current.key, setting)}
            onDelete={() => deleteElements({ nodes: [{ id: current.key }] })}
          />
        ) : null}
      </div>
    </>
  );
}

/** Steps are dragged onto the canvas, where they land (spec P4-06, item 2); a click adds nothing. */
function Palette({ catalog }: { catalog: WorkflowResponse["catalog"] }) {
  const { t } = useTranslation();
  return (
    <nav
      aria-label={t("workflows.palette")}
      className="flex w-44 shrink-0 flex-col gap-3 overflow-y-auto border-r border-border bg-surface p-3"
    >
      <p className="text-xs text-muted">{t("workflows.paletteHint")}</p>
      <p className="text-xs text-muted">{t("workflows.deleteHint")}</p>
      {palette(catalog).map((group) => (
        <div key={group.group} className="flex flex-col gap-1">
          <span className="text-[11px] font-medium tracking-wide text-muted uppercase">
            {t(`workflows.groups.${group.group as PaletteGroup}`)}
          </span>
          {group.kinds.map((kind) => {
            const Icon = ICONS[kind];
            return (
              <div
                key={kind}
                draggable
                onDragStart={(event) => {
                  event.dataTransfer.setData(STEP_MIME, kind);
                  event.dataTransfer.effectAllowed = "move";
                }}
                className="flex cursor-grab items-center gap-2 rounded-control border border-transparent px-2 py-1.5 text-sm select-none hover:border-border hover:bg-foreground/6 active:cursor-grabbing"
              >
                <Icon size={14} aria-hidden="true" />
                {t(`workflows.nodes.${kind}`)}
              </div>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
