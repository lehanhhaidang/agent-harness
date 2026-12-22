"use client";

import {
  Background,
  type Connection,
  type Edge,
  Panel,
  ReactFlow,
  useReactFlow,
} from "@xyflow/react";
import { Redo2, Undo2 } from "lucide-react";
import type { ReactNode, RefObject } from "react";
import { useTranslation } from "react-i18next";
import { useStore } from "zustand";

import { Button, IconButton } from "@/shared/ui";

import { CanvasControls } from "./canvas-controls";
import type { MenuTarget } from "./canvas-menu";
import { CanvasMiniMap } from "./canvas-minimap";
import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";
import { StepNode } from "./container-card";
import { rehomed } from "./containers";
import { FlowEdge } from "./flow-edge";
import { type CanvasNode, connectionEdge, type Graph, type NodeKind } from "./graph";
import { graphOf, type GraphStore } from "./graph-store";
import { STEP_MIME } from "./node-picker";
import { CARD_SIZE } from "./node-size";
import { NoteCard } from "./note-card";
import type { useCanvasActions } from "./use-canvas-actions";
import { MIN_ZOOM, openingViewport } from "./viewport";

const NODE_TYPES = { step: StepNode, note: NoteCard };
const EDGE_TYPES = { flow: FlowEdge };

type CanvasProps = {
  store: GraphStore;
  /** The canvas's steps with their catalog definitions, in the store's order. */
  graph: Graph;
  actions: ReturnType<typeof useCanvasActions>;
  canvas: RefObject<HTMLDivElement | null>;
  onOpen: () => void;
  onMenu: (target: MenuTarget) => void;
  /** Panels over the canvas. */
  children: ReactNode;
};

/** The graph itself: drawing it, and turning pointer gestures into changes of the store. */
export function Canvas({ store, graph, actions, canvas, onOpen, onMenu, children }: CanvasProps) {
  const { screenToFlowPosition } = useReactFlow();
  const colorMode = useCanvasColorMode();
  const { nodes, notes, edges, commit, changeNodes, changeEdges, select, settle, drop } =
    useStore(store);
  const parentOf = (key: string) => nodes.find((item) => item.id === key)?.parentId;
  const onDrop = (moved: { id: string }[]) => {
    const keys = new Set(moved.map((item) => item.id));
    drop((state) => rehomed(state, keys));
  };
  const shown: CanvasNode[] = [
    ...notes,
    ...nodes.map((item, i) => ({
      ...item,
      data: { node: graph.nodes[i] ?? item.data.node },
    })),
  ];

  /** No edge into Start, across a container, from a node to itself, or twice between the same handle and node. */
  const isValidConnection = (connection: Connection | Edge) =>
    connection.source !== connection.target &&
    parentOf(connection.source) === parentOf(connection.target) &&
    nodes.find((item) => item.id === connection.target)?.data.node.type !== "start" &&
    !edges.some(
      (edge) =>
        edge.source === connection.source &&
        edge.target === connection.target &&
        (edge.targetHandle ?? "in") === (connection.targetHandle ?? "in") &&
        (edge.sourceHandle ?? "out") === (connection.sourceHandle ?? "out"),
    );

  return (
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
        minZoom={MIN_ZOOM}
        forceColorMode={colorMode}
        style={EDGE_COLORS}
        defaultEdgeOptions={EDGE_OPTIONS}
        nodes={shown}
        edges={edges}
        nodeTypes={NODE_TYPES}
        edgeTypes={EDGE_TYPES}
        onNodesChange={changeNodes}
        onEdgesChange={changeEdges}
        onNodeDragStop={(_, __, moved) => onDrop(moved)}
        onSelectionDragStop={(_, moved) => onDrop(moved)}
        onBeforeDelete={() => {
          settle();
          return Promise.resolve(true);
        }}
        onDelete={settle}
        // A drag that starts on an unselected step moves it without opening its settings.
        selectNodesOnDrag={false}
        onConnect={(connection) =>
          commit((state) => ({ edges: [...state.edges, connectionEdge(connection)] }))
        }
        isValidConnection={isValidConnection}
        onConnectEnd={(event, state) => {
          if (
            state.isValid ||
            (state.toNode && state.toNode.id !== parentOf(state.fromNode?.id ?? "")) ||
            state.fromHandle?.type !== "source"
          )
            return;
          const point = "changedTouches" in event ? event.changedTouches[0] : event;
          if (!point || !state.fromNode) return;
          const at = screenToFlowPosition({ x: point.clientX, y: point.clientY });
          actions.appendAt(state.fromNode.id, state.fromHandle.id ?? "out", {
            x: at.x,
            y: at.y - CARD_SIZE / 2,
          });
        }}
        deleteKeyCode={["Backspace", "Delete"]}
        onNodeDoubleClick={(_, item) => item.type === "step" && onOpen()}
        onNodeContextMenu={(event, item) => {
          event.preventDefault();
          if (!item.selected) select([item.id]);
          onMenu({ x: event.clientX, y: event.clientY, on: "steps" });
        }}
        onSelectionContextMenu={(event) => {
          event.preventDefault();
          onMenu({ x: event.clientX, y: event.clientY, on: "steps" });
        }}
        onPaneContextMenu={(event) => {
          event.preventDefault();
          onMenu({ x: event.clientX, y: event.clientY, on: "canvas" });
        }}
        onPaneClick={actions.closePicker}
        onDragOver={(event) => {
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
        }}
        onDrop={(event) => {
          event.preventDefault();
          const kind = event.dataTransfer.getData(STEP_MIME) as NodeKind;
          if (!kind) return;
          actions.dropStep(kind, screenToFlowPosition({ x: event.clientX, y: event.clientY }));
        }}
        snapToGrid
        snapGrid={[20, 20]}
        onInit={(flow) => {
          const box = canvas.current?.getBoundingClientRect();
          if (box) void flow.setViewport(openingViewport(graph, box));
        }}
      >
        <Background gap={20} />
        <CanvasMiniMap />
        <CanvasControls>
          <HistoryButtons store={store} />
        </CanvasControls>
        <InsertionOffer store={store} actions={actions} />
        {children}
      </ReactFlow>
    </div>
  );
}

function HistoryButtons({ store }: { store: GraphStore }) {
  const { t } = useTranslation();
  const { canUndo, canRedo, undo, redo } = useStore(store);
  return (
    <>
      <IconButton
        size="sm"
        side="top"
        label={t("workflows.canvas.undo")}
        shortcut="Ctrl+Z"
        disabled={!canUndo}
        onClick={undo}
      >
        <Undo2 size={14} aria-hidden="true" />
      </IconButton>
      <IconButton
        size="sm"
        side="top"
        label={t("workflows.canvas.redo")}
        shortcut="Ctrl+Shift+Z"
        disabled={!canRedo}
        onClick={redo}
      >
        <Redo2 size={14} aria-hidden="true" />
      </IconButton>
    </>
  );
}

/** After an insertion: the next step still reads the step before the new one, unless the admin switches it. */
function InsertionOffer({ store, actions }: Pick<CanvasProps, "store" | "actions">) {
  const { t } = useTranslation();
  const { offer } = actions;
  const current = useStore(store, (state) =>
    offer ? JSON.stringify(graphOf(state)) === offer.resultJson : false,
  );
  if (!offer || !current) return null;
  const nameOf = (key?: string) => {
    const node = offer.after.nodes.find((item) => item.key === key);
    return node ? node.title || t(`workflows.nodes.${node.type}`) : key;
  };
  return (
    <Panel
      position="top-center"
      className="flex max-w-lg flex-wrap items-center gap-2 rounded-panel border border-border bg-surface p-3 text-sm shadow-lg"
    >
      <span>
        {t("workflows.editor.binding", {
          step: nameOf(offer.target),
          source: nameOf(offer.source),
        })}
      </span>
      <Button variant="secondary" onClick={actions.dismissOffer}>
        {t("workflows.editor.keepSource")}
      </Button>
      {offer.redirect ? (
        <Button onClick={actions.acceptOffer}>{t("workflows.editor.useNew")}</Button>
      ) : null}
    </Panel>
  );
}
