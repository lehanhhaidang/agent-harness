"use client";

import "@xyflow/react/dist/style.css";

import {
  Background,
  type Connection,
  type Edge,
  ViewportPortal,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useRef, useMemo, useState } from "react";
import { Play, Undo2, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  listWorkflowPinsOptions,
  listWorkflowRunsOptions,
  useApiErrorText,
  type WorkflowResponse,
} from "@/shared/api";
import { Button, FormError, IconButton, PanelSkeleton } from "@/shared/ui";

import {
  connectionEdge,
  type FlowNode,
  fromFlow,
  type Graph,
  type GraphNode,
  newKey,
  type NodeKind,
  withCatalog,
  STARTER_SETTINGS,
  toFlow,
} from "./graph";
import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";
import { useCurrentAdmin } from "@/features/session";
import { CanvasControls } from "./canvas-controls";
import { CanvasTools } from "./canvas-tools";
import { edgeStatuses, outdated, stepStatuses } from "./canvas-run";
import { insertStep, type Insertion } from "./insertion";
import { NodePicker, STEP_MIME } from "./node-picker";
import { Inspector, Timeline } from "./inspector";
import { CanvasMiniMap } from "./canvas-minimap";
import { openingViewport } from "./viewport";
import { NodeCard } from "./node-card";
import { CanvasViewProvider } from "./canvas-context";
import { FlowEdge } from "./flow-edge";
import { CARD_SIZE } from "./node-size";
import { roomInside, spotAfter } from "./placement";
import { NodePanel } from "./node-panel";
import { RunDialog, useRun } from "./run-panel";
import { TopBar } from "./top-bar";
import { useAutosave } from "./use-autosave";
import { useWorkflowProblems } from "./use-workflow-problems";
import { useWorkflow } from "./workflow-queries";

const NODE_TYPES = { step: NodeCard };
const EDGE_TYPES = { flow: FlowEdge };
/** Half a step card, so a dropped step lands centred under the pointer. */
const DROP_OFFSET = { x: CARD_SIZE / 2, y: CARD_SIZE / 2 };

/** The workflow canvas (spec P4-06, items 2-6). */
export function WorkflowEditor({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const workflow = useWorkflow(workflowId);
  // Restoring a version replaces the draft the canvas holds: start the canvas again from it.
  const [revision, setRevision] = useState(0);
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
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <ReactFlowProvider>
        <Editor
          key={workflowId + revision}
          workflow={workflow.data}
          onRestored={() => setRevision((value) => value + 1)}
        />
      </ReactFlowProvider>
    </div>
  );
}

function Editor({ workflow, onRestored }: { workflow: WorkflowResponse; onRestored: () => void }) {
  // The canvas owns the draft once loaded; a restore remounts it (see `revision`).
  const [initial] = useState(() => toFlow(workflow.draft as Graph));
  const [nodes, setNodes, onNodesChange] = useNodesState<FlowNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const [selected, setSelected] = useState<string | null>(null);
  const [pickedRun, setRunId] = useState<string | null>(null);
  // Until the admin picks a run, the canvas shows the newest one.
  const runs = useQuery(listWorkflowRunsOptions({ path: { workflow_id: workflow.id } }));
  const runId = pickedRun ?? runs.data?.[0]?.id ?? null;

  const { t } = useTranslation();
  const [notes, setNotes] = useState((workflow.draft as Graph).notes ?? []);
  const draft = useMemo(
    () => ({ ...fromFlow(nodes, edges), ...(notes.length ? { notes } : {}) }),
    [nodes, edges, notes],
  );
  const [inspect, setInspect] = useState(false);
  const { screenToFlowPosition, deleteElements } = useReactFlow();
  const colorMode = useCanvasColorMode();
  const admin = useCurrentAdmin();
  const account = admin.workspace_id + "." + admin.account_id;
  const [recent, setRecent] = useNodePreferences(account + ".recent");
  const [favorites, setFavorites] = useNodePreferences(account + ".favorites");
  const opener = useRef<HTMLElement | null>(null);
  const [picker, showPicker] = useState<{
    at: { x: number; y: number };
    edge?: Edge;
    source?: string;
    port?: string;
  } | null>(null);
  function setPicker(next: typeof picker) {
    if (next && !picker)
      opener.current =
        document.activeElement instanceof HTMLElement && document.activeElement !== document.body
          ? document.activeElement
          : trigger.current;
    showPicker(next);
  }
  const [undo, setUndo] = useState<{ before: Graph; after: string } | null>(null);
  const [offer, setOffer] = useState<Insertion | null>(null);
  const [incompatible, setIncompatible] = useState(false);
  const canvas = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  function center() {
    const rect = canvas.current!.getBoundingClientRect();
    return screenToFlowPosition({ x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 });
  }
  function close() {
    setPicker(null);
    setIncompatible(false);
    const origin = opener.current;
    (origin?.isConnected ? origin : trigger.current)?.focus();
  }
  function undoInsertion() {
    if (!undo || undo.after !== JSON.stringify(draft)) return;
    const old = toFlow(undo.before);
    setNodes(old.nodes);
    setEdges(old.edges);
    setSelected(null);
    setUndo(null);
    setOffer(null);
  }

  const graph = useMemo(() => withCatalog(draft, workflow.catalog), [draft, workflow.catalog]);
  const { status, server, report, retry, revision } = useAutosave(
    workflow.id,
    draft,
    workflow.draft_updated_at,
  );
  const problems = useWorkflowProblems(graph, server);
  const [checklistOpen, setChecklistOpen] = useState(false);
  const run = useRun(runId);
  const saving = status !== "idle" && status !== "saved";
  const stale = useMemo(
    () => outdated(draft, run.data?.graph as Graph | undefined),
    [draft, run.data?.graph],
  );
  const pins = useQuery(listWorkflowPinsOptions({ path: { workflow_id: workflow.id } }));
  const shown = useMemo(
    () => nodes.map((item, i) => ({ ...item, data: { node: graph.nodes[i] ?? item.data.node } })),
    [nodes, graph],
  );
  const canvasView = {
    steps: stepStatuses(draft, run.data, {
      stale,
      pinned: new Set(pins.data?.map((pin) => pin.key)),
      problem: problems.marked,
    }),
    edges: edgeStatuses(draft, run.data, stale),
    insertingInto: picker?.edge?.id,
    actions: {
      append: (source: string, port: string) => {
        const node = graph.nodes.find((item) => item.key === source);
        if (node) setPicker({ source, port, at: spotAfter(graph, node, port) });
      },
      insert: (id: string, at: { x: number; y: number }) =>
        setPicker({ edge: edges.find((edge) => edge.id === id), at }),
      disconnect: (id: string) => void deleteElements({ edges: [{ id }] }),
      remove: (key: string) => void deleteElements({ nodes: [{ id: key }] }),
      runButton: (key: string) => (
        <span className="contents [&>button]:size-7! [&>button]:border-0! [&>button]:p-0! [&>button]:shadow-none!">
          <RunDialog
            mode="node"
            target={key}
            workflowId={workflow.id}
            graph={draft}
            revision={revision}
            disabled={saving}
            onStarted={setRunId}
          >
            <Play size={14} aria-hidden="true" />
            <span className="sr-only">{t("workflows.canvas.runStep")}</span>
          </RunDialog>
        </span>
      ),
    },
  };
  const onConnect = useCallback(
    (connection: Connection) => setEdges((current) => [...current, connectionEdge(connection)]),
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
        (edge.targetHandle ?? "in") === (connection.targetHandle ?? "in") &&
        (edge.sourceHandle ?? "out") === (connection.sourceHandle ?? "out"),
    );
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
      settings: structuredClone(STARTER_SETTINGS[kind] ?? {}),
    };

    const source = picker?.edge?.source ?? picker?.source;
    const port = picker?.edge?.sourceHandle ?? picker?.port ?? "out";
    let nextEdges = edges;
    let shift = new Map<string, number>();
    if (source && picker) {
      if (!def.input_ports.length) {
        setIncompatible(true);
        return;
      }
      const upstream = graph.nodes.find((n) => n.key === source);
      if (node.settings.source && upstream?.definition?.collection_fields.length)
        node.settings.source = {
          node_key: source,
          port,
          path: [upstream.definition.collection_fields[0]],
        };
      if (picker.edge) {
        const edge = draft.edges[edges.findIndex((e) => e.id === picker.edge?.id)];
        if (edge) {
          const room = roomInside(graph, edge);
          node.position = room.at;
          shift = room.shift;
        }
        const inserted = edge && insertStep(draft, edge, { ...node, definition: def });
        if (!inserted) {
          setIncompatible(true);
          return;
        }
        nextEdges = toFlow(inserted.after).edges;
        setOffer(inserted.target ? inserted : null);
      } else {
        setOffer(null);
        nextEdges = [
          ...edges,
          connectionEdge({
            source,
            target: key,
            sourceHandle: port,
            targetHandle: def.input_ports[0] ?? "in",
          }),
        ];
      }
    } else setOffer(null);
    const moved = nodes.map((item) => {
      const by = shift.get(item.id);
      return by ? { ...item, position: { ...item.position, x: item.position.x + by } } : item;
    });
    const nextNodes = [...moved, ...toFlow({ nodes: [node], edges: [] }).nodes];
    setUndo({
      before: draft,
      after: JSON.stringify({
        ...fromFlow(nextNodes, nextEdges),
        ...(notes.length ? { notes } : {}),
      }),
    });
    setNodes(nextNodes);
    setEdges(nextEdges);
    setRecent([kind, ...recent.filter((k) => k !== kind)].slice(0, 5));
    close();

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
        retry={retry}
        revision={revision}
        problems={problems.all}
        checklistOpen={checklistOpen}
        onChecklistOpen={setChecklistOpen}
        onAttempt={problems.attempt}
        onReported={report}
        onSelect={setSelected}
        onRestored={onRestored}
      />
      <div
        className="relative flex min-h-0 flex-1 overflow-hidden"
        onKeyDown={(event) => {
          if ((event.target as HTMLElement).closest("input,textarea,select,[contenteditable=true]"))
            return;
          if (event.key === "+" || event.key === "Insert") {
            event.preventDefault();
            setPicker({ at: center() });
          }
          if (event.key === "Escape") {
            close();
            setInspect(false);
            setSelected(null);
          }
          if ((event.metaKey || event.ctrlKey) && event.key === "z") {
            event.preventDefault();
            undoInsertion();
          }
          if (
            event.key === "Enter" &&
            current &&
            (event.target as HTMLElement).closest(".react-flow__node")
          )
            setInspect(true);
        }}
      >
        {picker ? (
          <NodePicker
            catalog={workflow.catalog}
            close={close}
            onPick={(kind) => addNode(kind, picker.at)}
            recent={recent}
            favorites={favorites}
            toggle={(kind) =>
              setFavorites(
                favorites.includes(kind)
                  ? favorites.filter((k) => k !== kind)
                  : [kind, ...favorites],
              )
            }
          />
        ) : null}
        {incompatible ? (
          <div
            role="alert"
            className="absolute top-3 left-3 z-30 max-w-xs rounded-control border border-danger/40 bg-surface px-3 py-2 text-sm text-danger shadow-md md:left-[21rem]"
          >
            {t("workflows.editor.incompatible")}
          </div>
        ) : null}
        <div
          ref={canvas}
          className="min-w-0 flex-1"
          // The canvas does not take focus on its own: without this, a text setting keeps it and Delete
          // edits that text instead of deleting the selected step.
          onPointerDownCapture={() => {
            const active = document.activeElement;
            if (active instanceof HTMLElement && active.closest("aside")) active.blur();
          }}
        >
          <CanvasViewProvider value={canvasView}>
            <ReactFlow
              forceColorMode={colorMode}
              style={EDGE_COLORS}
              defaultEdgeOptions={EDGE_OPTIONS}
              nodes={shown}
              edges={edges}
              edgeTypes={EDGE_TYPES}
              onConnectEnd={(event, state) => {
                if (
                  !state.isValid &&
                  !state.toNode &&
                  state.fromHandle?.type === "source" &&
                  state.fromNode
                ) {
                  const point = "changedTouches" in event ? event.changedTouches[0] : event;
                  if (point)
                    setPicker({
                      at: screenToFlowPosition({ x: point.clientX, y: point.clientY }),
                      source: state.fromNode.id,
                      port: state.fromHandle.id ?? "out",
                    });
                }
              }}
              onNodeDoubleClick={(_, item) => {
                setSelected(item.id);
                setInspect(true);
              }}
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
              onNodeClick={(_, item) => {
                setSelected(item.id);
                setInspect(false);
              }}
              onPaneClick={() => {
                setSelected(null);
                setInspect(false);
                if (picker) close();
              }}
              snapToGrid
              snapGrid={[20, 20]}
              onInit={(flow) => {
                const box = canvas.current?.getBoundingClientRect();
                if (box) void flow.setViewport(openingViewport(draft, box));
              }}
            >
              <CanvasTools
                addRef={trigger}
                onAdd={() => setPicker({ at: center() })}
                onNote={() => setNotes([...notes, { ...center(), text: "" }])}
              />
              <Panel position="bottom-center">
                <RunDialog
                  variant="primary"
                  workflowId={workflow.id}
                  graph={draft}
                  revision={revision}
                  disabled={saving}
                  onStarted={setRunId}
                >
                  <Play size={14} aria-hidden="true" />
                  {t("workflows.testRun")}
                </RunDialog>
              </Panel>
              {offer && undo?.after === JSON.stringify(draft) ? (
                <Panel
                  position="top-center"
                  className="flex flex-wrap items-center gap-2 rounded-panel border border-border bg-surface p-3 text-sm shadow-lg"
                >
                  <span>
                    <b>{offer.target}</b> {t("workflows.editor.binding")}{" "}
                    <code>{offer.source}</code>
                  </span>
                  <Button variant="secondary" onClick={() => setOffer(null)}>
                    {t("workflows.editor.keepSource")}
                  </Button>
                  {offer.redirect ? (
                    <Button
                      onClick={() => {
                        const redirected = offer.redirect?.nodes.find(
                          (n) => n.key === offer.target,
                        );
                        if (!redirected) return;
                        const next = nodes.map((n) =>
                          n.id === offer.target ? { ...n, data: { node: redirected } } : n,
                        );
                        setNodes(next);
                        setUndo({
                          ...undo,
                          after: JSON.stringify({ ...draft, nodes: fromFlow(next, edges).nodes }),
                        });
                        setOffer(null);
                      }}
                    >
                      {t("workflows.editor.useNew")}
                    </Button>
                  ) : null}
                </Panel>
              ) : null}
              <ViewportPortal>
                {notes.map((note, i) => (
                  <div
                    key={i}
                    style={{ left: note.x, top: note.y }}
                    className="nodrag nopan absolute flex items-start gap-1 rounded-control border border-warning/40 bg-surface p-2 text-sm shadow-sm"
                  >
                    <textarea
                      aria-label={t("workflows.editor.note")}
                      value={note.text}
                      onChange={(e) =>
                        setNotes(
                          notes.map((n, j) => (i === j ? { ...n, text: e.target.value } : n)),
                        )
                      }
                    />
                    <IconButton
                      size="sm"
                      variant="danger"
                      label={t("common.delete")}
                      onClick={() => setNotes(notes.filter((_, j) => j !== i))}
                    >
                      <X size={14} aria-hidden="true" />
                    </IconButton>
                  </div>
                ))}
              </ViewportPortal>
              <Background gap={20} />
              <CanvasMiniMap />
              <CanvasControls>
                {undo?.after === JSON.stringify(draft) ? (
                  <IconButton
                    size="sm"
                    side="top"
                    label={t("workflows.editor.undo")}
                    shortcut="Ctrl+Z"
                    onClick={undoInsertion}
                  >
                    <Undo2 size={14} aria-hidden="true" />
                  </IconButton>
                ) : null}
              </CanvasControls>
            </ReactFlow>
          </CanvasViewProvider>
        </div>
        {current ? (
          <Inspector
            key={current.key}
            expanded={inspect}
            onExpand={setInspect}
            close={() => {
              setSelected(null);
              setInspect(false);
            }}
            node={current}
            graph={graph}
            workflowId={workflow.id}
            revision={revision}
            disabled={saving}
            runId={runId}
            onRun={setRunId}
          >
            <NodePanel
              key={current.key}
              node={current}
              graph={graph}
              problems={problems.shownFor(current.key)}
              workflowId={workflow.id}
              onChange={(change) => updateNode(current.key, change)}
              onLeave={(setting) => problems.leave(current.key, setting)}
              onDelete={() => deleteElements({ nodes: [{ id: current.key }] })}
            />
          </Inspector>
        ) : null}
      </div>
      <Timeline
        workflowId={workflow.id}
        runId={runId}
        onRun={setRunId}
        select={(key) => {
          setSelected(key);
          setInspect(true);
        }}
      />
    </>
  );
}

function useNodePreferences(key: string) {
  const [kinds, update] = useState<NodeKind[]>(() => {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem("workflow." + key) ?? "[]");
      return Array.isArray(saved)
        ? saved.filter((kind) => Object.hasOwn(STARTER_SETTINGS, kind))
        : [];
    } catch {
      return [];
    }
  });
  function save(next: NodeKind[]) {
    update(next);
    try {
      localStorage.setItem("workflow." + key, JSON.stringify(next));
    } catch {
      /* Private browsing may disable storage. */
    }
  }
  return [kinds, save] as const;
}
