"use client";

import { Handle, type NodeProps, Position, useEdges } from "@xyflow/react";
import {
  CircleCheck,
  CircleMinus,
  CircleX,
  Clock,
  CopyPlus,
  Ellipsis,
  History,
  LoaderCircle,
  Pin,
  Play,
  Plus,
  Power,
  Trash2,
  TriangleAlert,
  Pencil,
  Calendar,
  Split,
  Combine,
  ArrowDownUp,
  ListEnd,
  ListFilter,
  Sigma,
  Merge,
  Columns2,
  CodeXml,
  FileCode,
  FileText,
  Braces,
  Globe,
  FileInput,
  FileOutput,
  Table2,
  FileArchive,
  Rss,
  Timer,
  Workflow,
  OctagonX,
  CircleDot,
  ListTree,
  BookOpen,
  Bot,
  CircleStop,
  Flag,
  Funnel,
  GitBranch,
  RefreshCw,
  Reply,
  MessageCircleReply,
  ChartLine,
  NotebookText,
  Mail,
  Newspaper,
  Sheet,
  Coins,
  Repeat,
  Send,
  Sparkles,
  Type,
  UserCheck,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { cx, IconButton } from "@/shared/ui";

import { canDisable } from "./checks";
import { type CanvasActions, type StepStatus, useCanvasView } from "./canvas-context";
import { type FlowNode, type GraphNode, handlesOf, inputsOf, type NodeKind } from "./graph";
import { isNodeEffectActive, NodeEffect } from "./node-effect";
import { cardSize } from "./node-size";
import { summaryOf, type SummaryWords } from "./node-summary";

export const ICONS: Record<NodeKind, LucideIcon> = {
  edit_fields: Pencil,
  date_time: Calendar,
  split_out: Split,
  aggregate: Combine,
  sort: ArrowDownUp,
  limit: ListEnd,
  remove_duplicates: ListFilter,
  summarize: Sigma,
  merge: Merge,
  compare_datasets: Columns2,
  code: CodeXml,
  html: FileCode,
  markdown: FileText,
  xml: Braces,
  http_request: Globe,
  extract_from_file: FileInput,
  convert_to_file: FileOutput,
  data_table: Table2,
  compression: FileArchive,
  rss_feed_read: Rss,
  wait: Timer,
  execute_workflow: Workflow,
  stop_error: OctagonX,
  respond_to_webhook: Reply,
  no_op: CircleDot,
  switch: ListTree,
  filter: Funnel,
  start: Flag,
  agent: Bot,
  llm: Sparkles,
  tool: Wrench,
  knowledge: BookOpen,
  condition: GitBranch,
  for_each: Repeat,
  loop: RefreshCw,
  ask: UserCheck,
  template: Type,
  send: Send,
  reply: MessageCircleReply,
  coingecko: Coins,
  quickchart: ChartLine,
  notion: NotebookText,
  x: Newspaper,
  google_sheets: Sheet,
  gmail: Mail,
  end: CircleStop,
};

type CardStatus =
  | "invalid"
  | "failed"
  | "running"
  | "waiting"
  | "stale"
  | "pinned"
  | "succeeded"
  | "skipped"
  | "stopped"
  | "idle";

/** The one status a card shows, the most urgent first. */
export function cardStatus({ state, stale, pinned, problem }: StepStatus): CardStatus {
  if (problem) return "invalid";
  if (state === "failed" || state === "running" || state === "waiting") return state;
  if (state && stale) return "stale";
  if (pinned) return "pinned";
  return state ?? "idle";
}

const STATUS_ICONS: Record<Exclude<CardStatus, "idle">, { icon: LucideIcon; className: string }> = {
  invalid: { icon: TriangleAlert, className: "text-danger" },
  failed: { icon: CircleX, className: "text-danger" },
  running: {
    icon: LoaderCircle,
    className: "text-primary animate-spin motion-reduce:animate-none",
  },
  waiting: { icon: Clock, className: "text-warning" },
  stale: { icon: History, className: "text-warning" },
  pinned: { icon: Pin, className: "text-primary" },
  succeeded: { icon: CircleCheck, className: "text-success" },
  skipped: { icon: CircleMinus, className: "text-muted" },
  stopped: { icon: CircleStop, className: "text-muted" },
};

/** One step on the canvas: a square with its icon and status, its title and summary below. */
export function NodeCard({ id, data, selected }: NodeProps<FlowNode>) {
  const { t } = useTranslation();
  const words = useSummaryWords();
  const { steps, actions } = useCanvasView();
  const step = steps.get(id) ?? {};
  const node = data.node;
  const status = cardStatus(step);
  const active = isNodeEffectActive(step.state);
  const summary = summaryOf(node, words);
  const Icon = ICONS[node.type];
  return (
    <div
      data-kind={node.type}
      data-group={node.definition?.group}
      data-status={status}
      data-selected={selected || undefined}
      data-disabled={node.disabled || undefined}
      data-active={active ? "true" : undefined}
      style={cardSize(node)}
      className="wf-node group/node relative"
    >
      <div className="wf-card absolute inset-0" />
      {active ? <NodeEffect kind={node.type} /> : null}
      <InputHandles ports={inputsOf(node)} />
      <span className="wf-node-icon pointer-events-none absolute inset-0 z-[2] flex items-center justify-center">
        <Icon size={40} strokeWidth={1.75} aria-hidden="true" />
      </span>
      <StatusIcon status={status} elapsedMs={step.elapsedMs} />
      <div className="pointer-events-none absolute top-full left-1/2 flex w-48 -translate-x-1/2 flex-col gap-0.5 pt-2 text-center">
        <span className="line-clamp-2 text-sm leading-tight font-semibold break-words">
          {node.title || t(`workflows.nodes.${node.type}`)}
          {node.disabled ? (
            <span className="font-normal text-muted"> ({t("workflows.canvas.off")})</span>
          ) : null}
        </span>
        {node.title ? (
          <span className="truncate text-xs text-muted">{t(`workflows.nodes.${node.type}`)}</span>
        ) : null}
        {summary ? <span className="truncate text-xs text-muted">{summary}</span> : null}
      </div>
      <OutputHandles node={node} append={actions?.append} />
      {actions ? <CardToolbar step={node} selected={selected} actions={actions} /> : null}
    </div>
  );
}

export function StatusIcon({ status, elapsedMs }: { status: CardStatus; elapsedMs?: number }) {
  const { t } = useTranslation();
  if (status === "idle") return null;
  const { icon: Icon, className } = STATUS_ICONS[status];
  const name = t(`workflows.canvas.status.${status}`);
  const label =
    elapsedMs === undefined ? name : `${name} · ${t("workflows.took", { ms: elapsedMs })}`;
  return (
    <span role="img" aria-label={label} title={label} className="absolute top-1.5 right-1.5 z-[3]">
      <Icon size={18} aria-hidden="true" className={className} />
    </span>
  );
}

/** Quick actions above the card, on hover, when selected, or when one of them has keyboard focus. */
export function CardToolbar({
  step,
  selected,
  actions,
}: {
  step: GraphNode;
  selected: boolean;
  actions: CanvasActions;
}) {
  const { t } = useTranslation();
  /** There is one trigger, and "Test run" runs it. */
  const trigger = step.type === "start";
  return (
    <div
      className={cx(
        "nodrag nopan absolute bottom-full left-1/2 z-20 -translate-x-1/2 pb-2 transition-opacity duration-100 motion-reduce:transition-none",
        "group-hover/node:pointer-events-auto group-hover/node:opacity-100 focus-within:pointer-events-auto focus-within:opacity-100",
        selected ? "opacity-100" : "pointer-events-none opacity-0",
      )}
      onDoubleClick={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
    >
      <div className="flex items-center gap-0.5 rounded-control border border-border bg-surface p-0.5 shadow-md">
        {step.disabled || trigger ? null : (
          <IconButton
            size="sm"
            side="top"
            label={t("workflows.editor.node")}
            disabled={!actions.run}
            onClick={() => actions.run?.(step.key)}
          >
            <Play size={14} aria-hidden="true" />
          </IconButton>
        )}
        {step.disabled || canDisable(step) ? (
          <IconButton
            size="sm"
            side="top"
            label={t(step.disabled ? "workflows.canvas.turnOn" : "workflows.canvas.turnOff")}
            shortcut="D"
            aria-pressed={Boolean(step.disabled)}
            onClick={() => actions.toggleDisabled(step.key)}
          >
            <Power size={14} aria-hidden="true" />
          </IconButton>
        ) : null}
        {trigger ? null : (
          <IconButton
            size="sm"
            side="top"
            label={t("workflows.canvas.duplicate")}
            shortcut="Ctrl+D"
            onClick={() => actions.duplicate(step.key)}
          >
            <CopyPlus size={14} aria-hidden="true" />
          </IconButton>
        )}
        <IconButton
          size="sm"
          side="top"
          variant="danger"
          label={t("workflows.deleteStep")}
          shortcut="Del"
          onClick={() => actions.remove(step.key)}
        >
          <Trash2 size={14} aria-hidden="true" />
        </IconButton>
        <IconButton
          size="sm"
          side="top"
          label={t("workflows.canvas.more")}
          aria-haspopup="menu"
          onClick={(event) => {
            const box = event.currentTarget.getBoundingClientRect();
            actions.openMenu(step.key, { x: box.left, y: box.bottom + 4 });
          }}
        >
          <Ellipsis size={14} aria-hidden="true" />
        </IconButton>
      </div>
    </div>
  );
}

export function InputHandles({ ports }: { ports: string[] }) {
  return ports.map((port, index) => (
    <Handle
      key={port}
      id={port}
      type="target"
      position={Position.Left}
      style={{ top: `${((index + 1) / (ports.length + 1)) * 100}%` }}
      className="!z-10 !h-5 !w-2 !rounded-sm !border-0 !bg-muted"
    >
      {ports.length > 1 ? (
        <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-xs font-medium text-muted uppercase">
          {port}
        </span>
      ) : null}
    </Handle>
  ));
}

/** One output per branch: its name beside it when there are several, and "+" while nothing follows it. */
export function OutputHandles({
  node,
  append,
}: {
  node: GraphNode;
  append?: (key: string, port: string) => void;
}) {
  const { t } = useTranslation();
  const ports = handlesOf(node);
  const connected = new Set(
    useEdges()
      .filter((edge) => edge.source === node.key)
      .map((edge) => edge.sourceHandle ?? "out"),
  );
  return ports.map((port, index) => {
    const name = t(`workflows.handles.${port}`, { defaultValue: port });
    const top = `${((index + 1) / (ports.length + 1)) * 100}%`;
    return (
      <div key={port} className="contents">
        <Handle
          id={port}
          type="source"
          position={Position.Right}
          style={{ top }}
          className={cx(
            "!z-10 !size-3 !border-2 !border-background",
            port === "error" ? "!bg-danger" : "!bg-muted",
          )}
        />
        <div
          style={{ top }}
          className="pointer-events-none absolute left-full z-[5] flex -translate-y-1/2 items-center pl-2"
        >
          {ports.length > 1 ? (
            <span
              className={cx(
                "rounded bg-background px-1 text-xs whitespace-nowrap",
                port === "error" ? "text-danger" : "text-muted",
              )}
            >
              {name}
            </span>
          ) : null}
          {append && !connected.has(port) ? (
            <>
              <span aria-hidden="true" className="h-0.5 w-4 bg-muted/60" />
              <IconButton
                size="sm"
                variant="secondary"
                side="right"
                label={
                  ports.length > 1
                    ? t("workflows.canvas.addAfterPort", { port: name })
                    : t("workflows.canvas.addAfter")
                }
                className="nodrag nopan pointer-events-auto"
                onClick={(event) => {
                  event.stopPropagation();
                  append(node.key, port);
                }}
              >
                <Plus size={14} aria-hidden="true" />
              </IconButton>
            </>
          ) : null}
        </div>
      </div>
    );
  });
}

export function useSummaryWords(): SummaryWords {
  const { t } = useTranslation();
  return {
    daily: (time) => t("workflows.canvas.summary.daily", { time }),
    weekdays: (time) => t("workflows.canvas.summary.weekdays", { time }),
    webhook: t("workflows.triggers.webhook"),
    sse: t("workflows.triggers.sse"),
    form: t("workflows.triggers.form"),
    chat: t("workflows.triggers.chat"),
    manual: t("workflows.triggers.manual"),
    seconds: (count) => t("workflows.canvas.summary.seconds", { count }),
    items: (count) => t("workflows.canvas.items", { count }),
    rounds: (count) => t("workflows.canvas.summary.rounds", { count }),
    option: (value) => t(`workflows.canvas.summary.options.${value}`, { defaultValue: value }),
  };
}
