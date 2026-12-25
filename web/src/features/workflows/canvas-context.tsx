"use client";

import { createContext, useContext } from "react";

/** How a step looks after a run (spec P4-06, item 6). */
export type NodeState = "running" | "waiting" | "succeeded" | "failed" | "skipped" | "stopped";

export type StepStatus = {
  state?: NodeState;
  /** The step, or one before it, changed after this result. */
  stale?: boolean;
  pinned?: boolean;
  problem?: boolean;
  elapsedMs?: number;
};

/** What an edge carried in the run on screen. */
export type EdgeStatus = {
  state?: "taken" | "skipped" | "running" | "failed";
  items?: number;
};

/** What cards and edges can do; absent on a read-only canvas (a past run). */
export type CanvasActions = {
  /** Picks the step to add after this output. */
  append: (key: string, port: string) => void;
  /** Picks the first step inside a container. */
  addInside: (container: string) => void;
  insert: (edgeId: string, at: { x: number; y: number }) => void;
  disconnect: (edgeId: string) => void;
  duplicate: (key: string) => void;
  remove: (key: string) => void;
  /** Turns a step off or on; its input passes through while it is off. */
  toggleDisabled: (key: string) => void;
  openMenu: (key: string, at: { x: number; y: number }) => void;
  /** Runs one step with what it needs; null while the draft is saving or a run is starting. */
  run: ((key: string) => void) | null;
  editNote: (id: string, text: string) => void;
  colorNote: (id: string, color: string) => void;
  /** A resize ended: it is one step to undo. */
  settle: () => void;
};

export type CanvasView = {
  steps: ReadonlyMap<string, StepStatus>;
  edges: ReadonlyMap<string, EdgeStatus>;
  /** The edge whose "+" opened the picker: its buttons stay while the picker is open. */
  insertingInto?: string;
  actions?: CanvasActions;
};

const CanvasContext = createContext<CanvasView>({ steps: new Map(), edges: new Map() });

export const CanvasViewProvider = CanvasContext.Provider;

export function useCanvasView() {
  return useContext(CanvasContext);
}
