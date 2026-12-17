"use client";

import { Handle, type NodeProps, Position } from "@xyflow/react";
import {
  BookOpen,
  Bot,
  CircleStop,
  Flag,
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

import { cx } from "@/shared/ui";

import { type FlowNode, handlesOf, type NodeKind } from "./graph";

export const ICONS: Record<NodeKind, LucideIcon> = {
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
  running: "border-primary ring-2 ring-primary/30 motion-safe:animate-pulse",
  waiting: "border-warning ring-2 ring-warning/30",
  succeeded: "border-success",
  failed: "border-danger ring-2 ring-danger/20",
  skipped: "opacity-45",
};

export type StepData = { node: FlowNode["data"]["node"]; state?: NodeState; problem?: boolean };

/** One node on the canvas: its icon, title, key, and one output handle per branch. */
export function NodeCard({ data, selected }: NodeProps<FlowNode & { data: StepData }>) {
  const { t } = useTranslation();
  const { node, state, problem } = data;
  const Icon = ICONS[node.type];
  const handles = handlesOf(node);
  return (
    <div
      className={cx(
        "min-w-44 rounded-panel border bg-surface px-3 py-2 shadow-sm",
        selected ? "border-primary" : "border-border",
        state ? STATE_CLASS[state] : null,
        problem && !state && "border-danger",
      )}
    >
      {node.type !== "start" ? (
        <Handle type="target" position={Position.Left} className="!size-2.5 !bg-muted" />
      ) : null}
      <div className="flex items-center gap-2">
        <span className="flex size-6 items-center justify-center rounded bg-foreground/6">
          <Icon size={14} aria-hidden="true" />
        </span>
        <div className="flex min-w-0 flex-col">
          <span className="truncate text-sm font-medium">
            {node.title || t(`workflows.nodes.${node.type}`)}
          </span>
          <code className="truncate text-[11px] text-muted">{node.key}</code>
        </div>
        {problem ? (
          <span
            className="ml-auto size-2 rounded-full bg-danger"
            aria-label={t("workflows.hasProblems")}
          />
        ) : null}
      </div>
      {handles.map((handle, index) => (
        <Handle
          key={handle}
          id={handle}
          type="source"
          position={Position.Right}
          style={{ top: `${((index + 1) / (handles.length + 1)) * 100}%` }}
          className={cx("!size-2.5", handle === "error" ? "!bg-danger" : "!bg-primary")}
        >
          {handles.length > 1 ? (
            <span className="pointer-events-none absolute left-3 -translate-y-1/2 text-[10px] whitespace-nowrap text-muted">
              {t(`workflows.handles.${handle}`)}
            </span>
          ) : null}
        </Handle>
      ))}
    </div>
  );
}
