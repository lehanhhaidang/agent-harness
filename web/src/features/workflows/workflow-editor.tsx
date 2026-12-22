"use client";

import "@xyflow/react/dist/style.css";

import {
  addEdge,
  Background,
  type Connection,
  Controls,
  type Edge,
  MiniMap,
  ViewportPortal,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import { useCallback, useRef, useMemo, useState } from "react";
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
  withCatalog,
  STARTER_SETTINGS,
  toFlow,
} from "./graph";
import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";
import { useCurrentAdmin } from "@/features/session";
import { outdated } from "./canvas-run";
import { insertStep, type Insertion } from "./insertion";
import { NodePicker, STEP_MIME } from "./node-picker";
import { Inspector, Timeline } from "./inspector";
import { Button } from "@/shared/ui";
import { NodeCard, type NodeState } from "./node-card";
import { NodePanel } from "./node-panel";
import { useRun } from "./run-panel";
import { TopBar } from "./top-bar";
import { useAutosave } from "./use-autosave";
import { useWorkflowProblems } from "./use-workflow-problems";
import { useWorkflow } from "./workflow-queries";

const NODE_TYPES = { step: NodeCard };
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
      <div className="flex h-dvh max-h-dvh min-h-0 shrink-0 flex-col overflow-hidden">
        <ReactFlowProvider>
          <Editor
            key={workflowId + revision}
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

  const { t } = useTranslation();
  const [notes, setNotes] = useState((workflow.draft as Graph).notes ?? []);
  const draft = useMemo(
    () => ({ ...fromFlow(nodes, edges), ...(notes.length ? { notes } : {}) }),
    [nodes, edges, notes],
  );
  const [inspect, setInspect] = useState(false);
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
  const states = new Map(run.data?.nodes.map((item) => [item.key, item]));

  const stale = useMemo(
    () => outdated(draft, run.data?.graph as Graph | undefined),
    [draft, run.data?.graph],
  );
  const shown = nodes.map((item) => ({
    ...item,
    data: {
      ...item.data,
      node: graph.nodes.find((n) => n.key === item.id) ?? item.data.node,
      state: states.get(item.id)?.status as NodeState | undefined,
      problem: problems.marked.has(item.id),
      result: states.get(item.id),
      stale: stale.has(item.id),
      append: (port: string) =>
        setPicker({ source: item.id, port, at: { x: item.position.x + 270, y: item.position.y } }),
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
        (edge.targetHandle ?? "in") === (connection.targetHandle ?? "in") &&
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
      settings: structuredClone(STARTER_SETTINGS[kind] ?? {}),
    };

    const source = picker?.edge?.source ?? picker?.source;
    const port = picker?.edge?.sourceHandle ?? picker?.port ?? "out";
    let nextEdges = edges;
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
        const inserted = edge && insertStep(draft, edge, { ...node, definition: def });
        if (!inserted) {
          setIncompatible(true);
          return;
        }
        nextEdges = toFlow(inserted.after).edges;
        setOffer(inserted.target ? inserted : null);
      } else {
        setOffer(null);
        nextEdges = addEdge(
          { source, target: key, sourceHandle: port, targetHandle: def.input_ports[0] ?? "in" },
          edges,
        );
      }
    } else setOffer(null);
    const nextNodes = [...nodes, ...toFlow({ nodes: [node], edges: [] }).nodes];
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
        onRun={setRunId}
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
            className="absolute top-14 left-2 z-30 md:left-80 bg-surface p-2 text-danger"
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
          <ReactFlow
            forceColorMode={colorMode}
            style={EDGE_COLORS}
            defaultEdgeOptions={EDGE_OPTIONS}
            nodes={shown}
            edges={edges.map((edge) => {
              const result = states.get(edge.source);
              const port = edge.sourceHandle ?? "out";
              const output =
                result?.ports[port] ?? (result?.handle === port ? result.outputs : undefined);
              const label = Array.isArray(output?.items) ? output.items.length : undefined;
              const used = output !== undefined && !stale.has(edge.source);
              return {
                ...edge,
                label,
                style: used
                  ? {
                      stroke: port === "error" ? "var(--color-danger)" : "var(--color-success)",
                      strokeWidth: 2,
                    }
                  : { opacity: result ? 0.45 : 1 },
              };
            })}
            onEdgeDoubleClick={(event, edge) =>
              setPicker({
                edge,
                at: screenToFlowPosition({ x: event.clientX - 88, y: event.clientY - 24 }),
              })
            }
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
            fitView
            fitViewOptions={{ maxZoom: 1, padding: 0.3 }}
          >
            <Panel position="top-left" className="flex flex-wrap gap-1">
              <button
                type="button"
                ref={trigger}
                className="rounded-control bg-primary px-3 py-1 text-sm text-white"
                onClick={() => setPicker({ at: center() })}
              >
                + {t("workflows.editor.add")}
              </button>
              <Button
                variant="secondary"
                onClick={() => setNotes([...notes, { ...center(), text: "" }])}
              >
                + {t("workflows.editor.note")}
              </Button>
              {undo?.after === JSON.stringify(draft) ? (
                <Button variant="secondary" onClick={undoInsertion}>
                  {t("workflows.editor.undo")}
                </Button>
              ) : null}
              {current ? (
                <Button variant="secondary" onClick={() => setInspect(true)}>
                  {t("workflows.editor.inspect")}
                </Button>
              ) : null}
              {edges
                .filter((edge) => edge.selected)
                .map((edge) => (
                  <Button
                    variant="secondary"
                    key={edge.id}
                    onClick={() => setPicker({ edge, at: center() })}
                  >
                    {t("workflows.editor.insert")}
                  </Button>
                ))}
            </Panel>
            {offer && undo?.after === JSON.stringify(draft) ? (
              <Panel
                position="bottom-center"
                className="flex flex-wrap items-center gap-2 rounded-panel border border-border bg-surface p-3 text-sm shadow-lg"
              >
                <span>
                  <b>{offer.target}</b> {t("workflows.editor.binding")} <code>{offer.source}</code>
                </span>
                <Button variant="secondary" onClick={() => setOffer(null)}>
                  {t("workflows.editor.keepSource")}
                </Button>
                {offer.redirect ? (
                  <Button
                    onClick={() => {
                      const redirected = offer.redirect?.nodes.find((n) => n.key === offer.target);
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
                  className="nodrag nopan absolute flex rounded-control bg-amber-100 p-2 text-sm text-amber-950 shadow"
                >
                  <textarea
                    aria-label={t("workflows.editor.note")}
                    value={note.text}
                    onChange={(e) =>
                      setNotes(notes.map((n, j) => (i === j ? { ...n, text: e.target.value } : n)))
                    }
                  />
                  <button
                    type="button"
                    aria-label={t("common.delete")}
                    onClick={() => setNotes(notes.filter((_, j) => j !== i))}
                  >
                    ×
                  </button>
                </div>
              ))}
            </ViewportPortal>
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
            disabled={status !== "idle" && status !== "saved"}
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
