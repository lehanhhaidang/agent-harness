"use client";

import { Handle, type NodeProps, Position } from "@xyflow/react";
import {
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
  Repeat,
  Send,
  Sparkles,
  Type,
  UserCheck,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import type { WorkflowRunResponse } from "@/shared/api";
import { cx } from "@/shared/ui";

import { type FlowNode, type Handle as BranchHandle, handlesOf, type NodeKind } from "./graph";
import { isNodeEffectActive, NodeEffect } from "./node-effect";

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
  end: CircleStop,
};

/** How a node looks after a run (spec P4-06, item 6). */
export type NodeState = "running" | "waiting" | "succeeded" | "failed" | "skipped";

const STATE_CLASS: Record<NodeState, string> = {
  running: "",
  waiting: "",
  succeeded: "border-success",
  failed: "border-danger ring-2 ring-danger/20",
  skipped: "opacity-45",
};

export type StepData = {
  node: FlowNode["data"]["node"];
  state?: NodeState;
  problem?: boolean;
  result?: WorkflowRunResponse["nodes"][number];
  stale?: boolean;
  append?: (port: string) => void;
};

/** One node on the canvas: its icon, title, key, and one output handle per branch. */
export function NodeCard({ data, selected }: NodeProps<FlowNode & { data: StepData }>) {
  const { t } = useTranslation();
  const { node, state, problem, result, stale } = data;
  const elapsed =
    result?.started_at && result.finished_at
      ? Date.parse(result.finished_at) - Date.parse(result.started_at)
      : undefined;
  const Icon = ICONS[node.type];
  const handles = handlesOf(node);
  const effectActive = isNodeEffectActive(state);
  return (
    <div
      data-kind={node.type}
      data-state={state}
      data-active={effectActive ? "true" : undefined}
      className={cx(
        "wf-node relative min-w-44 rounded-panel border bg-surface px-3 py-2 shadow-sm",
        selected ? "border-primary" : "border-border",
        state && !effectActive ? STATE_CLASS[state] : null,
        problem && !state && "border-danger",
      )}
    >
      {effectActive ? <NodeEffect kind={node.type} /> : null}
      {(
        node.definition?.input_ports ??
        (node.type === "start"
          ? []
          : ["merge", "compare_datasets"].includes(node.type)
            ? ["a", "b"]
            : ["in"])
      ).map((port, index, ports) => (
        <Handle
          key={port}
          id={port}
          type="target"
          position={Position.Left}
          style={{ top: ((index + 1) / (ports.length + 1)) * 100 + "%" }}
          className="!z-10 !size-2.5 !bg-muted"
        >
          {ports.length > 1 ? (
            <span className="pointer-events-none absolute right-3 -translate-y-1/2 text-xs uppercase">
              {port}
            </span>
          ) : null}
        </Handle>
      ))}
      <div className="relative z-[2] flex items-center gap-2">
        <span className="wf-node-icon relative flex size-6 items-center justify-center overflow-hidden rounded bg-foreground/6">
          <Icon size={14} aria-hidden="true" className="relative z-[1]" />
        </span>
        <div className="flex min-w-0 flex-col">
          <span className="truncate text-sm font-medium">
            {node.title || t(`workflows.nodes.${node.type}`)}
          </span>
          <code className="truncate text-[11px] text-muted">{node.key}</code>
          {state ? (
            <span className="text-xs">
              {stale ? t("workflows.editor.stale") : t(`workflows.states.${state}`)}{" "}
              {elapsed !== undefined ? elapsed + " ms" : null}{" "}
              {Array.isArray(result?.outputs.items)
                ? result.outputs.items.length + " " + t("workflows.editor.rows")
                : null}
            </span>
          ) : null}
        </div>
        {problem ? (
          <span
            className="ml-auto size-2 rounded-full bg-danger"
            aria-label={t("workflows.hasProblems")}
          />
        ) : null}
      </div>
      <SourceHandles handles={handles} />
      {selected && data.append ? (
        <div className="nodrag absolute top-full left-0 flex gap-1 pt-1">
          {handles.map((h) => (
            <button
              key={h}
              className="rounded-control border border-border bg-surface px-1 text-xs whitespace-nowrap"
              type="button"
              aria-label={t("workflows.editor.add") + " " + h}
              onClick={(event) => {
                event.stopPropagation();
                data.append?.(h);
              }}
            >
              + {h}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function SourceHandles({ handles }: { handles: BranchHandle[] }) {
  const { t } = useTranslation();
  return handles.map((handle, index) => (
    <Handle
      key={handle}
      id={handle}
      type="source"
      position={Position.Right}
      style={{ top: `${((index + 1) / (handles.length + 1)) * 100}%` }}
      className={cx("!z-10 !size-2.5", handle === "error" ? "!bg-danger" : "!bg-primary")}
    >
      {handles.length > 1 ? (
        <span className="pointer-events-none absolute left-3 -translate-y-1/2 text-[10px] whitespace-nowrap text-muted">
          {["true", "false", "approved", "rejected", "error"].includes(handle)
            ? t(`workflows.handles.${handle as "true"}`)
            : handle}
        </span>
      ) : null}
    </Handle>
  ));
}
