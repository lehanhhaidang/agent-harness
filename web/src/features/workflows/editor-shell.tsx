"use client";

import { useQuery } from "@tanstack/react-query";
import { Panel } from "@xyflow/react";
import { Play } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useStore } from "zustand";

import { useCurrentAdmin } from "@/features/session";
import {
  listWorkflowPinsOptions,
  listWorkflowRunsOptions,
  type WorkflowResponse,
} from "@/shared/api";
import { Button } from "@/shared/ui";

import { Canvas } from "./canvas";
import { type CanvasView, CanvasViewProvider } from "./canvas-context";
import { CanvasMenu, type MenuTarget } from "./canvas-menu";
import { edgeStatuses, outdated, stepStatuses } from "./canvas-run";
import { CanvasTools } from "./canvas-tools";
import { FirstStep } from "./first-step";
import { fitsInside, type Graph, withCatalog } from "./graph";
import { createGraphStore, graphOf, withStep } from "./graph-store";
import { Inspector } from "./inspector";
import { NodePanel } from "./node-panel";
import { NodePicker } from "./node-picker";
import { useRunSnapshot, useRunState } from "./run-data";
import { RunLog } from "./run-log";
import { useQuickRun } from "./run-panel";
import { TopBar } from "./top-bar";
import { hasTrigger } from "./triggers";
import { useAutosave } from "./use-autosave";
import { switchable, useCanvasActions } from "./use-canvas-actions";
import { useNodePreferences } from "./use-node-preferences";
import { useShortcuts } from "./use-shortcuts";
import { useWorkflowProblems } from "./use-workflow-problems";

/** The editor around the canvas: its bar, the step picker, the inspector and the run bar. */
export function Editor({
  workflow,
  onRestored,
}: {
  workflow: WorkflowResponse;
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  // The canvas owns the draft once loaded; a restore remounts it.
  const [store] = useState(() => createGraphStore(workflow.draft as Graph));
  const { nodes, edges, notes } = useStore(store);
  const draft = useMemo(() => graphOf({ nodes, edges, notes }), [nodes, edges, notes]);
  const graph = useMemo(() => withCatalog(draft, workflow.catalog), [draft, workflow.catalog]);
  const { status, server, report, retry, revision } = useAutosave(
    workflow.id,
    draft,
    workflow.draft_updated_at,
  );
  const saving = status !== "idle" && status !== "saved";
  const problems = useWorkflowProblems(graph, server);
  const [checklistOpen, setChecklistOpen] = useState(false);

  const [pickedRun, setPickedRun] = useState<string | null>(null);
  const [logOpen, setLogOpen] = useState(false);
  /** A run just started: show it, step by step. */
  const setRunId = (id: string) => {
    setPickedRun(id);
    setLogOpen(true);
  };
  // Until the admin picks a run, the canvas shows the newest one.
  const runs = useQuery(listWorkflowRunsOptions({ path: { workflow_id: workflow.id } }));
  const runId = pickedRun ?? runs.data?.[0]?.id ?? null;

  const quick = useQuickRun({
    workflowId: workflow.id,
    graph: draft,
    revision,
    onStarted: setRunId,
  });
  const canRun = !saving && !quick.pending;

  // The inspector shows the one selected step; with several selected there is nothing single to show.
  const chosen = nodes.filter((node) => node.selected);
  const current =
    chosen.length === 1 ? graph.nodes.find((node) => node.key === chosen[0]?.id) : undefined;
  const [expanded, setExpanded] = useState(false);
  const [menu, setMenu] = useState<MenuTarget | null>(null);
  const open = (key: string) => store.getState().select([key]);
  const close = () => {
    store.getState().select([]);
    setExpanded(false);
  };

  const canvas = useRef<HTMLDivElement>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  const picks = usePicks();
  const actions = useCanvasActions({
    store,
    graph,
    catalog: workflow.catalog,
    canvas,
    addButton,
    onAdded: picks.remember,
  });
  const chosenKeys = new Set(chosen.map((node) => node.id));
  const toggles = switchable(graph, chosenKeys);
  const selectAll = () => store.getState().select([...nodes, ...notes].map((node) => node.id));

  useShortcuts({
    undo: store.getState().undo,
    redo: store.getState().redo,
    selectAll,
    duplicate: actions.duplicate,
    toggleDisabled: () => actions.toggleDisabled(chosenKeys),
    add: actions.openPickerAtCenter,
    run: () => canRun && graph.nodes.length > 0 && quick.run(),
    open: () => {
      if (current) setExpanded(true);
      return current !== undefined;
    },
    escape: () => {
      if (actions.picker) actions.closePicker();
      else close();
    },
    copy: actions.copy,
    cut: actions.cut,
    paste: actions.paste,
  });

  const view = useRunView({ workflow, draft, runId, problem: problems.marked });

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
        onSelect={open}
        onRestored={onRestored}
      />
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {actions.picker ? (
          <NodePicker
            catalog={
              actions.picker.parent
                ? workflow.catalog.filter((def) => fitsInside(def.type))
                : workflow.catalog
            }
            close={actions.closePicker}
            onPick={(kind) => actions.picker && actions.add(kind, actions.picker.at)}
            onPreset={(preset) =>
              actions.picker &&
              actions.add("http_request", actions.picker.at, undefined, {
                title: t(`workflows.presets.items.${preset.id}.title`),
                settings: preset.settings(),
              })
            }
            recent={picks.recent}
            favorites={picks.favorites}
            toggle={picks.toggleFavorite}
            onTrigger={
              hasTrigger(graph) || actions.picker.parent
                ? undefined
                : (kind) => actions.picker && actions.addTrigger(kind, actions.picker.at)
            }
          />
        ) : null}
        {actions.incompatible ? (
          <p
            role="alert"
            className="absolute top-3 left-3 z-30 max-w-xs rounded-control border border-danger/40 bg-surface px-3 py-2 text-sm text-danger shadow-md md:left-[21rem]"
          >
            {t("workflows.editor.incompatible")}
          </p>
        ) : null}
        <CanvasViewProvider
          value={{
            ...view,
            insertingInto: actions.picker?.edge?.id,
            actions: {
              append: actions.append,
              insert: actions.insertInto,
              disconnect: actions.disconnect,
              duplicate: (key) => actions.duplicate(new Set([key])),
              remove: (key) => actions.remove([key]),
              toggleDisabled: (key) => actions.toggleDisabled(new Set([key])),
              editNote: actions.editNote,
              colorNote: actions.colorNote,
              addInside: actions.addInside,
              settle: actions.resized,
              openMenu: (key, at) => {
                if (!chosen.some((node) => node.id === key)) open(key);
                setMenu({ ...at, on: "steps" });
              },
              run: canRun ? quick.run : null,
            },
          }}
        >
          <Canvas
            store={store}
            graph={graph}
            actions={actions}
            canvas={canvas}
            onOpen={() => setExpanded(true)}
            onMenu={setMenu}
          >
            <CanvasTools
              addRef={addButton}
              onAdd={actions.openPickerAtCenter}
              onNote={actions.addNote}
              onTidy={actions.tidy}
            />
            {graph.nodes.length ? (
              <Panel position="bottom-center" className="max-sm:!mb-16">
                <Button disabled={!canRun} onClick={() => quick.run()}>
                  <Play size={14} aria-hidden="true" />
                  {t("workflows.testRun")}
                </Button>
              </Panel>
            ) : (
              <FirstStep onAdd={actions.openPickerAtCenter} />
            )}
          </Canvas>
        </CanvasViewProvider>
        {quick.dialog}
        <CanvasMenu
          target={menu}
          onClose={() => setMenu(null)}
          onOpen={current ? () => setExpanded(true) : null}
          onCopy={actions.copyFromMenu}
          onCut={actions.cutFromMenu}
          onDuplicate={() => actions.duplicate()}
          onDelete={() =>
            actions.remove(
              [...chosen, ...notes.filter((note) => note.selected)].map(({ id }) => id),
            )
          }
          onToggleDisabled={toggles.length ? () => actions.toggleDisabled(chosenKeys) : null}
          disabled={toggles.every((node) => node.disabled)}
          onlyNotes={chosen.length === 0}
          onTidy={actions.tidy}
          onAdd={actions.openPickerAtCenter}
          onPaste={actions.pasteFromMenu}
          onSelectAll={selectAll}
        />
        {current ? (
          <Inspector
            key={current.key}
            expanded={expanded}
            onExpand={setExpanded}
            close={close}
            node={current}
            runId={runId}
            onRun={setRunId}
            workflowId={workflow.id}
            revision={revision}
            disabled={saving}
            graph={graph}
          >
            <NodePanel
              key={current.key}
              node={current}
              graph={graph}
              problems={problems.shownFor(current.key)}
              workflowId={workflow.id}
              onChange={(change) =>
                store
                  .getState()
                  .edit(fieldOf(current, change), (state) => withStep(state, current.key, change))
              }
              onLeave={(setting) => {
                store.getState().settle();
                problems.leave(current.key, setting);
              }}
              onDelete={() => actions.remove([current.key])}
            />
          </Inspector>
        ) : null}
      </div>
      <RunLog
        workflowId={workflow.id}
        runId={runId}
        graph={graph}
        open={logOpen && !(current && expanded)}
        onOpenChange={(next) => {
          setLogOpen(next);
          if (next) setExpanded(false);
        }}
        onRun={setPickedRun}
        onOpenStep={(key) => {
          open(key);
          setExpanded(true);
        }}
      />
    </>
  );
}

/** Names what a change touches, so typing in one setting is one step to undo and the next setting another. */
function fieldOf(node: Graph["nodes"][number], change: Partial<Graph["nodes"][number]>): string {
  const settings = change.settings ?? {};
  const changed = Object.keys({ ...node.settings, ...settings }).filter(
    (name) => change.settings && node.settings[name] !== settings[name],
  );
  return [node.key, ...Object.keys(change), ...changed].join("\u0000");
}

/** What the run on screen says about each step and connection. */
function useRunView({
  workflow,
  draft,
  runId,
  problem,
}: {
  workflow: WorkflowResponse;
  draft: Graph;
  runId: string | null;
  problem: ReadonlySet<string>;
}): Pick<CanvasView, "steps" | "edges"> {
  const steps = useRunState(runId).data?.nodes;
  const snapshot = useRunSnapshot(runId).data?.graph;
  const pins = useQuery(listWorkflowPinsOptions({ path: { workflow_id: workflow.id } }));
  const stale = useMemo(() => outdated(draft, snapshot), [draft, snapshot]);
  const pinned = new Set(pins.data?.map((pin) => pin.key));
  return {
    steps: stepStatuses(draft, steps, { stale, pinned, problem }),
    edges: edgeStatuses(draft, steps, stale),
  };
}

const RECENT_KINDS = 5;

/** The step kinds this admin picked last or marked as favorites. */
function usePicks() {
  const admin = useCurrentAdmin();
  const account = `${admin.workspace_id}.${admin.account_id}`;
  const [recent, setRecent] = useNodePreferences(`${account}.recent`);
  const [favorites, setFavorites] = useNodePreferences(`${account}.favorites`);
  return {
    recent,
    favorites,
    remember: (kind: (typeof recent)[number]) =>
      setRecent([kind, ...recent.filter((other) => other !== kind)].slice(0, RECENT_KINDS)),
    toggleFavorite: (kind: (typeof recent)[number]) =>
      setFavorites(
        favorites.includes(kind)
          ? favorites.filter((other) => other !== kind)
          : [kind, ...favorites],
      ),
  };
}
