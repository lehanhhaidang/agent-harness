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
import { History, Play, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type DraftSavedResponse,
  apiErrorCode,
  type ProblemResponse,
  useApiErrorText,
  type WorkflowResponse,
} from "@/shared/api";
import {
  Button,
  ConfirmButton,
  cx,
  FormError,
  Input,
  PanelSkeleton,
  Switch,
  useToast,
} from "@/shared/ui";

import {
  type FlowNode,
  fromFlow,
  type Graph,
  type GraphNode,
  newKey,
  type NodeKind,
  PALETTE,
  STARTER_SETTINGS,
  toFlow,
  variablesFor,
} from "./graph";
import { ICONS, NodeCard, type NodeState } from "./node-card";
import { NodeSettings } from "./node-settings";
import { LastRun, RunDialog, useRunStates } from "./run-panel";
import { VersionsDialog } from "./versions-dialog";
import { WebhookAddress } from "./webhook-address";
import { EDGE_COLORS, EDGE_OPTIONS, useCanvasColorMode } from "./canvas-style";
import {
  useDeleteWorkflow,
  usePublishWorkflow,
  useSaveWorkflowDraft,
  useSetWorkflowEnabled,
  useWorkflow,
} from "./workflow-queries";

const NODE_TYPES = { step: NodeCard };
const SAVE_DELAY_MS = 700;
const STEP_MIME = "application/x-workflow-step";
/** Problems about how a step is connected, not about one of its settings. */
const STRUCTURE_CODES = new Set([
  "unknown_handle",
  "invalid_edge",
  "duplicate_edge",
  "unknown_node",
]);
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
  const graph = useMemo(() => fromFlow(nodes, edges), [nodes, edges]);
  const { problems: found, status, report } = useAutosave(workflow.id, graph);
  const [checked, setChecked] = useState(false);
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());
  // A problem shows once its setting was edited, and every problem once the admin tried to publish:
  // a step just added is not "wrong" before anyone filled it in.
  const problems = checked
    ? found
    : found.filter((problem) => touched.has(`${problem.node}:${problem.setting?.split(".")[0]}`));
  const states = useRunStates(runId);

  const shown = nodes.map((item) => ({
    ...item,
    data: {
      ...item.data,
      state: states[item.id] as NodeState | undefined,
      problem: problems.some((problem) => problem.node === item.id),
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
    const key = newKey(
      kind,
      nodes.map((item) => item.id),
    );
    const node: GraphNode = {
      key,
      type: kind,
      title: "",
      position: { x: Math.round(at.x), y: Math.round(at.y) },
      settings: structuredClone(STARTER_SETTINGS[kind]),
    };
    setNodes((current) => [...current, ...toFlow({ nodes: [node], edges: [] }).nodes]);
    setSelected(key);
  };
  const updateNode = (key: string, change: Partial<GraphNode>) => {
    const before = nodes.find((item) => item.id === key)?.data.node.settings ?? {};
    if (change.settings) {
      const edited = Object.keys({ ...before, ...change.settings }).filter(
        (name) => JSON.stringify(before[name]) !== JSON.stringify(change.settings?.[name]),
      );
      setTouched((old) => new Set([...old, ...edited.map((name) => `${key}:${name}`)]));
    }
    setNodes((current) =>
      current.map((item) =>
        item.id === key ? { ...item, data: { node: { ...item.data.node, ...change } } } : item,
      ),
    );
  };
  const current = nodes.find((item) => item.id === selected)?.data.node;

  return (
    <>
      <TopBar
        workflow={workflow}
        status={status}
        problems={problems}
        allProblems={found}
        onCheck={() => setChecked(true)}
        onProblems={report}
        onSelect={setSelected}
        onRun={setRunId}
        onRestored={onRestored}
        graph={graph}
        saving={status === "saving"}
      />
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <Palette />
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
            problems={problems.filter((problem) => problem.node === current.key)}
            runId={runId}
            workflowId={workflow.id}
            onChange={(change) => updateNode(current.key, change)}
            onDelete={() => deleteElements({ nodes: [{ id: current.key }] })}
          />
        ) : null}
      </div>
    </>
  );
}

/**
 * Saves the draft a moment after each change; the problems that block publishing come back with it.
 * Nothing is saved until the graph differs from the one loaded or last saved, so opening the canvas never
 * writes over the draft.
 */
function useAutosave(workflowId: string, graph: Graph) {
  const save = useSaveWorkflowDraft();
  const [saved, setSaved] = useState<DraftSavedResponse | null>(null);
  const serialized = JSON.stringify(graph);
  const lastSaved = useRef(serialized);
  const { mutate } = save;
  useEffect(() => {
    if (serialized === lastSaved.current) return;
    const timer = setTimeout(() => {
      lastSaved.current = serialized;
      mutate(
        { path: { workflow_id: workflowId }, body: { graph: JSON.parse(serialized) } },
        { onSuccess: setSaved },
      );
    }, SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [serialized, workflowId, mutate]);
  const status = save.isPending ? "saving" : save.isError ? "error" : saved ? "saved" : "idle";
  /** Problems the server reported otherwise, such as when publishing a draft not saved since it was opened. */
  const report = (problems: ProblemResponse[]) =>
    setSaved((old) => ({ updated_at: old?.updated_at ?? "", problems }));
  return { problems: saved?.problems ?? [], status, report };
}

/** Deletes the workflow with its versions and runs, after a confirmation, and goes back to the list. */
function DeleteWorkflowButton({ workflow }: { workflow: WorkflowResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const router = useRouter();
  const remove = useDeleteWorkflow();
  return (
    <ConfirmButton
      variant="ghost"
      title={t("workflows.deleteTitle", { name: workflow.name })}
      description={t("workflows.deleteDescription")}
      confirmLabel={t("common.delete")}
      cancelLabel={t("common.cancel")}
      disabled={remove.isPending}
      onConfirm={() =>
        remove.mutate(
          { path: { workflow_id: workflow.id } },
          {
            onSuccess: () => router.push("/workflows"),
            onError: (error) => toast.add({ title: errorText(error) }),
          },
        )
      }
    >
      <Trash2 size={14} aria-hidden="true" />
      <span className="sr-only">{t("workflows.deleteWorkflow")}</span>
    </ConfirmButton>
  );
}

/** The problems a `422 invalid_workflow` lists, or null for any other error. */
function invalidWorkflowProblems(error: unknown): ProblemResponse[] | null {
  if (apiErrorCode(error) !== "invalid_workflow") return null;
  const problems = (error as { problems?: unknown }).problems;
  return Array.isArray(problems) ? (problems as ProblemResponse[]) : null;
}

function TopBar({
  workflow,
  status,
  problems,
  allProblems,
  onCheck,
  onProblems,
  onSelect,
  onRun,
  onRestored,
  graph,
  saving,
}: {
  workflow: WorkflowResponse;
  status: string;
  problems: ProblemResponse[];
  allProblems: ProblemResponse[];
  onCheck: () => void;
  onProblems: (problems: ProblemResponse[]) => void;
  onSelect: (key: string | null) => void;
  onRun: (runId: string) => void;
  onRestored: () => void;
  graph: Graph;
  saving: boolean;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const publish = usePublishWorkflow(workflow.id);
  const enable = useSetWorkflowEnabled();
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border bg-surface px-4 py-2">
      <Link href="/workflows" className="text-sm text-muted hover:text-foreground">
        {t("workflows.title")}
      </Link>
      <span aria-hidden="true" className="text-muted">
        /
      </span>
      <span className="text-sm font-semibold">{workflow.name}</span>
      <span role="status" className="text-xs text-muted">
        {status === "saving" ? t("common.saving") : status === "saved" ? t("common.saved") : null}
        {status === "error" ? t("workflows.saveFailed") : null}
      </span>
      {problems.length ? (
        <button
          type="button"
          className="cursor-pointer text-xs text-danger hover:underline"
          onClick={() => onSelect(problems.find((problem) => problem.node)?.node ?? null)}
        >
          {t("workflows.problems", { count: problems.length })}
        </button>
      ) : null}
      <div className="ml-auto flex items-center gap-2">
        <RunDialog workflowId={workflow.id} graph={graph} disabled={saving} onStarted={onRun}>
          <Play size={14} aria-hidden="true" />
          {t("workflows.testRun")}
        </RunDialog>
        <Button
          variant="secondary"
          disabled={publish.isPending || saving}
          onClick={() => {
            onCheck();
            if (allProblems.length) {
              onSelect(allProblems.find((problem) => problem.node)?.node ?? null);
              toast.add({ title: t("workflows.problems", { count: allProblems.length }) });
              return;
            }
            publish.mutate(
              { path: { workflow_id: workflow.id } },
              {
                onSuccess: (version) =>
                  toast.add({ title: t("workflows.published", { version: version.version }) }),
                onError: (error) => {
                  const reported = invalidWorkflowProblems(error);
                  if (reported) {
                    onProblems(reported);
                    onSelect(reported.find((problem) => problem.node)?.node ?? null);
                  }
                  toast.add({ title: errorText(error) });
                },
              },
            );
          }}
        >
          <Upload size={14} aria-hidden="true" />
          {t("workflows.publish")}
        </Button>
        <VersionsDialog workflowId={workflow.id} onRestored={onRestored} />
        <DeleteWorkflowButton workflow={workflow} />
        <Link
          href={`/workflows/${workflow.id}/runs`}
          className="inline-flex items-center gap-1 text-sm text-muted hover:text-foreground"
        >
          <History size={14} aria-hidden="true" />
          {t("workflows.runs")}
        </Link>
        <label className="flex cursor-pointer items-center gap-2 text-sm">
          <Switch
            checked={workflow.enabled}
            disabled={enable.isPending}
            onCheckedChange={(enabled) =>
              enable.mutate(
                { path: { workflow_id: workflow.id }, body: { enabled } },
                { onError: (error) => toast.add({ title: errorText(error) }) },
              )
            }
          />
          {t("workflows.on")}
        </label>
      </div>
    </div>
  );
}

/** Steps are dragged onto the canvas, where they land (spec P4-06, item 2); a click adds nothing. */
function Palette() {
  const { t } = useTranslation();
  return (
    <nav
      aria-label={t("workflows.palette")}
      className="flex w-44 shrink-0 flex-col gap-3 overflow-y-auto border-r border-border bg-surface p-3"
    >
      <p className="text-xs text-muted">{t("workflows.paletteHint")}</p>
      <p className="text-xs text-muted">{t("workflows.deleteHint")}</p>
      {PALETTE.map((group) => (
        <div key={group.group} className="flex flex-col gap-1">
          <span className="text-[11px] font-medium tracking-wide text-muted uppercase">
            {t(`workflows.groups.${group.group}`)}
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

function NodePanel({
  node,
  graph,
  problems,
  runId,
  workflowId,
  onChange,
  onDelete,
}: {
  node: GraphNode;
  graph: Graph;
  problems: ProblemResponse[];
  runId: string | null;
  workflowId: string;
  onChange: (change: Partial<GraphNode>) => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const [tab, setTab] = useState<"settings" | "run">("settings");
  const problemOf = (setting: string) => {
    const found = problems.find((problem) => problem.setting === setting);
    return found ? t(`workflows.problemCodes.${found.code}`, { defaultValue: found.code }) : null;
  };
  return (
    <aside className="nokey flex min-h-0 w-96 shrink-0 flex-col pb-24 gap-4 overflow-y-auto overscroll-contain *:shrink-0 border-l border-border bg-surface p-4">
      <div className="flex flex-col gap-1.5">
        <Input
          aria-label={t("workflows.nodeTitle")}
          placeholder={t(`workflows.nodes.${node.type}`)}
          value={node.title}
          onChange={(event) => onChange({ title: event.target.value })}
        />
        <div className="flex items-center justify-between gap-2">
          <code className="text-xs text-muted">{node.key}</code>
          {node.type === "start" ? null : (
            <Button variant="ghost" className="h-7 px-2 text-danger" onClick={onDelete}>
              <Trash2 size={14} aria-hidden="true" />
              {t("workflows.deleteStep")}
            </Button>
          )}
        </div>
      </div>
      <div role="tablist" className="flex gap-2 border-b border-border">
        {(["settings", "run"] as const).map((name) => (
          <button
            key={name}
            role="tab"
            type="button"
            aria-selected={tab === name}
            onClick={() => setTab(name)}
            className={cx(
              "cursor-pointer px-2 pb-1 text-sm",
              tab === name ? "border-b-2 border-primary" : "text-muted hover:text-foreground",
            )}
          >
            {t(`workflows.tabs.${name}`)}
          </button>
        ))}
      </div>
      {tab === "settings" ? (
        <>
          {problems
            // Problems of a setting show under it; the rest (how the step is connected) show here.
            .filter((problem) => !problem.setting || STRUCTURE_CODES.has(problem.code))
            .map((problem) => (
              <p
                key={`${problem.code}:${problem.setting}`}
                role="alert"
                className="text-xs text-danger"
              >
                {t(`workflows.problemCodes.${problem.code}`, { defaultValue: problem.code })}
              </p>
            ))}
          <NodeSettings
            node={node}
            settings={node.settings}
            variables={variablesFor(graph, node.key)}
            problemOf={problemOf}
            onChange={(settings) => onChange({ settings })}
          />
          {node.type === "start" && node.settings.webhook ? (
            <WebhookAddress workflowId={workflowId} />
          ) : null}
        </>
      ) : (
        <LastRun runId={runId} nodeKey={node.key} />
      )}
    </aside>
  );
}
