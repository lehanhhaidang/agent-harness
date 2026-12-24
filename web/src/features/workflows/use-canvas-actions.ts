"use client";

import { type Edge, useReactFlow } from "@xyflow/react";
import { type RefObject, useState } from "react";
import { useTranslation } from "react-i18next";

import type { WorkflowResponse } from "@/shared/api";
import { useToast } from "@/shared/ui";

import { arrange } from "./auto-layout";
import { canDisable } from "./checks";
import { copySteps, pasteSteps, readClip } from "./clipboard";
import { containerAt, fitContainers } from "./containers";
import {
  connectionEdge,
  type Graph,
  type GraphNode,
  newKey,
  isContainer,
  fitsInside,
  type NodeKind,
  STARTER_SETTINGS,
  toFlow,
  withoutDefinition,
} from "./graph";
import {
  graphOf,
  type GraphStore,
  withDisabled,
  withNote,
  withoutSteps,
  withStep,
} from "./graph-store";
import { type Insertion, insertStep } from "./insertion";
import { blockSize, CARD_SIZE, cardSize, INSIDE, STEP_X } from "./node-size";
import { freeSpot, roomInside, siblings, spotAfter } from "./placement";
import { type TriggerKind, TRIGGERS } from "./triggers";
import { FIT_PADDING } from "./viewport";

type XY = { x: number; y: number };
/**
 * Where the step picked next goes: on its own, after an output, or into a connection. `at` counts from the container
 * `parent` when there is one.
 */
export type PickerTarget = {
  at: XY;
  edge?: Edge;
  source?: string;
  port?: string;
  parent?: string;
};
/** After an insertion, the next step may still read from the step before the new one. */
export type Offer = Insertion & { resultJson: string };

type Options = {
  store: GraphStore;
  /** The canvas's graph with each step's catalog definition. */
  graph: Graph;
  catalog: WorkflowResponse["catalog"];
  canvas: RefObject<HTMLElement | null>;
  /** Gets focus back when the picker closes, unless something else opened it. */
  addButton: RefObject<HTMLElement | null>;
  /** A step was added from the picker. */
  onAdded: (kind: NodeKind) => void;
};

/** What the admin does to the graph: add, insert, connect, copy, paste, delete. */
export function useCanvasActions({ store, graph, catalog, canvas, addButton, onAdded }: Options) {
  const { screenToFlowPosition, fitView } = useReactFlow();
  const [picker, setPicker] = useState<(PickerTarget & { opener: HTMLElement | null }) | null>(
    null,
  );
  const [offer, setOffer] = useState<Offer | null>(null);
  const [incompatible, setIncompatible] = useState(false);

  const center = () => {
    const box = canvas.current?.getBoundingClientRect();
    if (!box) return { x: 0, y: 0 };
    return screenToFlowPosition({ x: box.x + box.width / 2, y: box.y + box.height / 2 });
  };
  const openPicker = (target: PickerTarget) => {
    const active = document.activeElement;
    const opener =
      picker?.opener ??
      (active instanceof HTMLElement && active !== document.body ? active : addButton.current);
    setIncompatible(false);
    setPicker({ ...target, opener });
  };
  const closePicker = () => {
    if (!picker) return;
    setPicker(null);
    setIncompatible(false);
    (picker.opener?.isConnected ? picker.opener : addButton.current)?.focus();
  };

  const parentOf = (key?: string) =>
    graph.nodes.find((node) => node.key === key)?.parent ?? undefined;
  /** A point of the canvas as a place in the container `parent`. */
  const within = (parent: string | undefined, at: XY): XY => {
    const from = store.getState().nodes.find((item) => item.id === parent)?.position;
    return from ? { x: at.x - from.x, y: at.y - from.y } : at;
  };

  const stepOf = (kind: NodeKind, at: XY, parent?: string): GraphNode | null => {
    const definition = catalog
      .filter((def) => def.type === kind)
      .toSorted((a, b) => b.version - a.version)[0];
    if (!definition) return null;
    return {
      key: newKey(
        kind,
        graph.nodes.map((node) => node.key),
      ),
      type: kind,
      version: definition.version,
      title: "",
      position: { x: Math.round(at.x), y: Math.round(at.y) },
      settings: structuredClone(STARTER_SETTINGS[kind] ?? {}),
      definition,
      ...(parent ? { parent } : {}),
    };
  };

  const insert = (node: GraphNode, into: Edge): boolean => {
    const current = graphOf(store.getState());
    const edge = current.edges[store.getState().edges.findIndex((item) => item.id === into.id)];
    if (!edge) return false;
    const { at, shift } = roomInside(graph, edge, cardSize(node).width);
    const position = { x: at.x, y: at.y - above(node) };
    const inserted = insertStep(current, edge, { ...node, position });
    if (!inserted) return false;
    store.getState().commit(({ nodes }) => ({
      nodes: [
        ...nodes.map((item) => {
          const by = shift.get(item.id);
          return by ? { ...item, position: { ...item.position, x: item.position.x + by } } : item;
        }),
        ...stepNodes([{ ...node, position }]),
      ],
      edges: toFlow(inserted.after).edges,
    }));
    if (inserted.target)
      setOffer({ ...inserted, resultJson: JSON.stringify(graphOf(store.getState())) });
    return true;
  };

  /** Adds the workflow's trigger, joined to the one step nothing leads to yet. */
  const addTrigger = (kind: TriggerKind, at: XY) => {
    const roots = graph.nodes.filter(
      (node) => !graph.edges.some((edge) => edge.target === node.key),
    );
    const [first] = roots.length === 1 ? roots : [];
    const spot = first ? { x: first.position.x - STEP_X, y: first.position.y } : at;
    const node = stepOf("start", spot);
    if (!node) return;
    node.settings = TRIGGERS.find((trigger) => trigger.kind === kind)?.settings() ?? {};
    store.getState().commit(({ nodes, edges }) => ({
      nodes: [...nodes, ...stepNodes([node])],
      edges: [...edges, ...(first ? [linkInto(node.key, first)] : [])],
    }));
    closePicker();
    store.getState().select([node.key]);
  };

  const add = (
    kind: NodeKind,
    at: XY,
    parent = picker?.parent,
    ready?: Pick<GraphNode, "title" | "settings">,
  ) => {
    const node = stepOf(kind, at, parent);
    if (!node || kind === "start") return;
    Object.assign(node, ready);
    if (parent && !fitsInside(kind)) {
      setIncompatible(true);
      return;
    }
    // As in other workflow editors, a first step that is not a trigger brings the manual one.
    const trigger = graph.nodes.length ? null : stepOf("start", { x: at.x - STEP_X, y: at.y });
    const source = picker?.edge?.source ?? picker?.source;
    const port = picker?.edge?.sourceHandle ?? picker?.port ?? "out";
    const input = node.definition?.input_ports[0];
    if (source) {
      if (!input) {
        setIncompatible(true);
        return;
      }
      const [field] =
        graph.nodes.find((item) => item.key === source)?.definition?.collection_fields ?? [];
      if (node.settings.source && field)
        node.settings.source = { node_key: source, port, path: [field] };
      else if (node.settings.source && picker?.edge) {
        // The step before names no list of its own (Start does not): read the one the next step reads from it.
        const read = graph.nodes.find((item) => item.key === picker.edge?.target)?.settings.source;
        if ((read as { node_key?: string } | undefined)?.node_key === source)
          node.settings.source = structuredClone(read);
      }
    }
    if (isContainer(node)) {
      const spot = { x: node.position.x, y: node.position.y - above(node) };
      node.position = freeSpot(siblings(graph, parent), spot, blockSize(node));
    }
    setOffer(null);
    if (picker?.edge) {
      if (!insert(node, picker.edge)) {
        setIncompatible(true);
        return;
      }
    } else {
      const link = source
        ? [
            connectionEdge({
              source,
              sourceHandle: port,
              target: node.key,
              targetHandle: input ?? "in",
            }),
          ]
        : [];
      store.getState().commit(({ nodes, edges }) => ({
        nodes: [...nodes, ...stepNodes(trigger ? [trigger, node] : [node])],
        edges: [...edges, ...(trigger ? [linkInto(trigger.key, node)] : link)],
      }));
    }
    onAdded(kind);
    closePicker();
    store.getState().select([node.key]);
  };

  const remove = (keys: Iterable<string>) => {
    const gone = new Set(keys);
    store.getState().commit((state) => withoutSteps(state, gone));
  };

  return {
    picker,
    openPicker,
    closePicker,
    openPickerAtCenter: () => openPicker({ at: center() }),
    incompatible,
    center,
    add,
    /** A step dragged from the picker: into the container under it, or onto the canvas. */
    dropStep: (kind: NodeKind, at: XY) => {
      const parent = containerAt(store.getState().nodes, at, kind)?.id;
      const corner = { x: at.x - CARD_SIZE / 2, y: at.y - CARD_SIZE / 2 };
      add(kind, within(parent, corner), parent);
    },
    /** Opens the picker for a step after `source`, at a point of the canvas. */
    appendAt: (source: string, port: string, at: XY) => {
      const parent = parentOf(source);
      openPicker({ source, port, parent, at: within(parent, at) });
    },
    addInside: (parent: string) => openPicker({ parent, at: { x: INSIDE.left, y: INSIDE.top } }),
    addTrigger,
    append: (source: string, port: string) => {
      const node = graph.nodes.find((item) => item.key === source);
      if (node)
        openPicker({ source, port, parent: parentOf(source), at: spotAfter(graph, node, port) });
    },
    insertInto: (id: string, at: XY) => {
      const edge = store.getState().edges.find((item) => item.id === id);
      openPicker({ edge, at, parent: parentOf(edge?.source) });
    },
    disconnect: (id: string) =>
      store.getState().commit(({ edges }) => ({ edges: edges.filter((edge) => edge.id !== id) })),
    remove,
    /** Turns the steps off, or on when all of them are off. Steps that decide a route are left alone. */
    toggleDisabled: (keys: ReadonlySet<string>) => {
      const steps = switchable(graph, keys);
      if (!steps.length) return;
      const disabled = steps.some((node) => !node.disabled);
      store
        .getState()
        .commit((state) => withDisabled(state, new Set(steps.map((node) => node.key)), disabled));
    },
    addNote: () => store.getState().commit((state) => withNote(state, center())),
    editNote: (id: string, text: string) =>
      store.getState().edit(id, ({ notes }) => ({
        notes: notes.map((note) =>
          note.id === id ? { ...note, data: { ...note.data, text } } : note,
        ),
      })),
    colorNote: (id: string, color: string) =>
      store.getState().commit(({ notes }) => ({
        notes: notes.map((note) =>
          note.id === id ? { ...note, data: { ...note.data, color } } : note,
        ),
      })),
    tidy: async () => {
      const places = await arrange(graph);
      store.getState().commit(({ nodes }) => ({
        nodes: nodes.map((node) => {
          const place = places.get(node.id);
          if (!place) return node;
          const { size, ...position } = place;
          return { ...node, position, ...size };
        }),
      }));
      // The canvas takes the new positions first.
      requestAnimationFrame(() => void fitView({ maxZoom: 1, padding: FIT_PADDING }));
    },
    offer,
    dismissOffer: () => setOffer(null),
    /** Makes the step after the inserted one read the inserted step's output. */
    acceptOffer: () => {
      const target = offer?.redirect?.nodes.find((node) => node.key === offer.target);
      if (target)
        store
          .getState()
          .commit((state) => withStep(state, target.key, { settings: target.settings }));
      setOffer(null);
    },
    /** A frame was resized: it still holds all its steps. */
    resized: () => store.getState().drop(({ nodes }) => ({ nodes: fitContainers(nodes) })),
    ...useClipboard({ store, graph, catalog, center, remove }),
  };
}

type ClipboardOptions = Pick<Options, "store" | "graph" | "catalog"> & {
  center: () => XY;
  remove: (keys: Iterable<string>) => void;
};

function useClipboard({ store, graph, catalog, center, remove }: ClipboardOptions) {
  const { t } = useTranslation();
  const toast = useToast();
  const selected = () =>
    new Set(
      store
        .getState()
        .nodes.filter((node) => node.selected)
        .map((node) => node.id),
    );
  const place = (text: string, at: XY, parent?: string | null): boolean => {
    const clip = readClip(text, catalog);
    if (!clip) return false;
    const pasted = pasteSteps(graph, clip, at, parent);
    const flow = toFlow(pasted);
    store.getState().commit(({ nodes, edges }) => ({
      nodes: [...nodes, ...flow.nodes],
      edges: [...edges, ...flow.edges],
    }));
    store.getState().select(pasted.nodes.map((node) => node.key));
    return true;
  };
  const copy = () => copySteps(graph, selected());
  const cut = () => {
    const text = copy();
    if (text !== null) remove(selected());
    return text;
  };
  const write = async (text: string | null): Promise<boolean> => {
    if (text === null) return false;
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      toast.add({ title: t("workflows.canvas.cannotCopy") });
      return false;
    }
  };
  return {
    copy,
    cut,
    paste: (text: string) => place(text, center()),
    duplicate: (keys: ReadonlySet<string> = selected()) => {
      const text = copySteps(graph, keys);
      if (text === null) return;
      const copied = graph.nodes.filter(
        (node) =>
          keys.has(node.key) && node.type !== "start" && !(node.parent && keys.has(node.parent)),
      );
      // Copies stay in the container only when every step comes from that one.
      const parents = new Set(copied.map((node) => node.parent ?? null));
      const [parent] = parents.size === 1 ? parents : [];
      place(
        text,
        {
          x: Math.min(...copied.map((node) => node.position.x)),
          y: Math.min(...copied.map((node) => node.position.y)),
        },
        parent,
      );
    },
    /** The menu has no clipboard event to use, so it asks the browser. */
    copyFromMenu: () => write(copy()),
    cutFromMenu: async () => {
      const keys = selected();
      if (await write(copy())) remove(keys);
    },
    pasteFromMenu: async () => {
      let text: string;
      try {
        text = await navigator.clipboard.readText();
      } catch {
        toast.add({ title: t("workflows.canvas.cannotPaste") });
        return;
      }
      if (!place(text, center())) toast.add({ title: t("workflows.canvas.notSteps") });
    },
  };
}

/** How much higher a container starts than a card whose connections run at the same height. */
function above(node: GraphNode) {
  return isContainer(node) ? (cardSize(node).height - CARD_SIZE) / 2 : 0;
}

function linkInto(source: string, node: GraphNode): Edge {
  return connectionEdge({
    source,
    sourceHandle: "out",
    target: node.key,
    targetHandle: node.definition?.input_ports[0] ?? "in",
  });
}

function stepNodes(nodes: GraphNode[]) {
  return toFlow({ nodes: nodes.map(withoutDefinition), edges: [] }).nodes;
}

/** The steps among `keys` that can be turned off or on. */
export function switchable(graph: Graph, keys: ReadonlySet<string>): GraphNode[] {
  return graph.nodes.filter((node) => keys.has(node.key) && (node.disabled || canDisable(node)));
}
