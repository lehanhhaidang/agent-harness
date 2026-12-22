import type { Edge, EdgeChangeset, NodeChangeset } from "@xyflow/react";
import { temporal } from "zundo";
import { createStore } from "zustand/vanilla";

import { fitContainers, withInside } from "./containers";
import {
  type CanvasNode,
  type FlowNode,
  fromFlow,
  fromNoteNodes,
  type Graph,
  type GraphNode,
  type NoteNode,
  toFlow,
  toNoteNodes,
} from "./graph";

export type Canvas = { nodes: FlowNode[]; edges: Edge[]; notes: NoteNode[] };

export type GraphState = Canvas & {
  canUndo: boolean;
  canRedo: boolean;
  /** One change, one step to undo: add, delete, connect, paste. */
  commit: (change: (canvas: Canvas) => Partial<Canvas>) => void;
  /** The end of a drag: what the drop changes belongs to the same step to undo as the move. */
  drop: (change: (canvas: Canvas) => Partial<Canvas> | null) => void;
  /** Typing: changes to the same field become one step once it pauses. */
  edit: (field: string, change: (canvas: Canvas) => Partial<Canvas>) => void;
  /** Moves, measures and selection coming from the canvas; a move is one step once it ends. */
  changeNodes: (changes: NodeChangeset<CanvasNode>) => void;
  changeEdges: (changes: EdgeChangeset<Edge>) => void;
  /** Selects exactly these steps; not a step to undo. */
  select: (keys: Iterable<string>) => void;
  /** Ends the change in progress, so the next one is a separate step. */
  settle: () => void;
  undo: () => void;
  redo: () => void;
};

const HISTORY_LIMIT = 50;
const SETTLE_AFTER_MS = 500;

/** The part of the canvas that is saved: no selection, no measured sizes. */
export function graphOf({ nodes, edges, notes }: Canvas): Graph {
  const saved = fromNoteNodes(notes);
  return { ...fromFlow(nodes, edges), ...(saved.length ? { notes: saved } : {}) };
}

/**
 * The canvas and its history. The canvas changes freely while the admin drags or types; `history` holds the graph
 * after each finished change, and only that is undone and redone.
 */
export function createGraphStore(initial: Graph) {
  const start: Canvas = { ...toFlow(initial), notes: toNoteNodes(initial.notes ?? []) };
  const history = createStore<{ graph: Graph }>()(
    temporal(() => ({ graph: graphOf(start) }), { limit: HISTORY_LIMIT }),
  );

  return createStore<GraphState>()((set, get) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let typing: string | null = null;

    const available = () => {
      const { pastStates, futureStates } = history.temporal.getState();
      return { canUndo: pastStates.length > 0, canRedo: futureStates.length > 0 };
    };
    const settle = () => {
      clearTimeout(timer);
      typing = null;
      const graph = graphOf(get());
      if (JSON.stringify(graph) === JSON.stringify(history.getState().graph)) return;
      history.setState({ graph });
      set(available());
    };
    const settleLater = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        // A drag held still is not finished: `onNodeDragStop` settles it.
        const { nodes, notes } = get();
        if (![...nodes, ...notes].some((node) => node.dragging)) settle();
      }, SETTLE_AFTER_MS);
    };
    const show = () => {
      const { graph } = history.getState();
      const old = new Map(get().nodes.map((node) => [node.id, node]));
      const flow = toFlow(graph);
      set({
        nodes: flow.nodes.map((node) => ({
          ...node,
          measured: old.get(node.id)?.measured,
          selected: old.get(node.id)?.selected,
        })),
        edges: flow.edges,
        notes: toNoteNodes(graph.notes ?? []),
        ...available(),
      });
    };

    return {
      ...start,
      canUndo: false,
      canRedo: false,
      commit: (change) => {
        settle();
        set(change(get()));
        const { nodes } = get();
        if (nodes.some((node) => node.parentId)) set({ nodes: fitContainers(nodes) });
        settle();
      },
      drop: (change) => {
        const changed = change(get());
        if (changed) set(changed);
        settle();
      },
      edit: (field, change) => {
        if (typing !== null && typing !== field) settle();
        typing = field;
        // The change can be undone from its first letter, before it settles.
        set({ ...change(get()), canUndo: true, canRedo: false });
        settleLater();
      },
      changeNodes: (changes) => {
        const all = changes.applyTo([...get().notes, ...get().nodes]);
        set({
          nodes: all.filter((node) => node.type === "step"),
          notes: all.filter((node) => node.type === "note"),
        });
        settleLater();
      },
      changeEdges: (changes) => {
        set({ edges: changes.applyTo(get().edges) });
        settleLater();
      },
      select: (keys) => {
        const chosen = new Set(keys);
        const mark = <T extends CanvasNode>(node: T): T =>
          Boolean(node.selected) === chosen.has(node.id)
            ? node
            : { ...node, selected: chosen.has(node.id) };
        set({
          nodes: get().nodes.map(mark),
          notes: get().notes.map(mark),
          edges: get().edges.map((edge) => (edge.selected ? { ...edge, selected: false } : edge)),
        });
      },
      settle,
      undo: () => {
        settle();
        history.temporal.getState().undo();
        show();
      },
      redo: () => {
        settle();
        history.temporal.getState().redo();
        show();
      },
    };
  });
}

export type GraphStore = ReturnType<typeof createGraphStore>;

/** The canvas with one step changed. */
export function withStep(canvas: Canvas, key: string, change: Partial<GraphNode>): Partial<Canvas> {
  return {
    nodes: canvas.nodes.map((item) =>
      item.id === key ? { ...item, data: { node: { ...item.data.node, ...change } } } : item,
    ),
  };
}

/** The canvas without these steps, the ones inside them, their connections, and these notes. */
export function withoutSteps(canvas: Canvas, chosen: ReadonlySet<string>): Partial<Canvas> {
  const keys = withInside(
    canvas.nodes.map((item) => ({ key: item.id, parent: item.parentId })),
    chosen,
  );
  const nodes = canvas.nodes.filter((item) => !keys.has(item.id));
  const left = new Set(nodes.map((item) => item.id));
  return {
    nodes,
    notes: canvas.notes.filter((note) => !keys.has(note.id)),
    edges: canvas.edges.filter((edge) => left.has(edge.source) && left.has(edge.target)),
  };
}

/** The canvas with an empty note at `at`. */
export function withNote(canvas: Canvas, at: { x: number; y: number }): Partial<Canvas> {
  const next = Math.max(-1, ...canvas.notes.map((note) => Number(note.id.split(":")[1]))) + 1;
  return { notes: [...canvas.notes, ...toNoteNodes([{ ...at, text: "" }], next)] };
}

/** The canvas with these steps turned off (their input passes through) or on again. */
export function withDisabled(
  canvas: Canvas,
  keys: ReadonlySet<string>,
  disabled: boolean,
): Partial<Canvas> {
  return {
    nodes: canvas.nodes.map((item) => {
      if (!keys.has(item.id) || Boolean(item.data.node.disabled) === disabled) return item;
      const node = { ...item.data.node };
      delete node.disabled;
      return { ...item, data: { node: disabled ? { ...node, disabled } : node } };
    }),
  };
}
