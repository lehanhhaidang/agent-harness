"use client";

import { Trash2 } from "lucide-react";
import { type FocusEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, cx, Input } from "@/shared/ui";

import type { Problem } from "./checks";
import { type FieldIssue, LeaveSettingContext } from "./field-issues";
import { type Graph, type GraphNode, upstreamOf, variablesFor } from "./graph";
import { NodeSettings } from "./node-settings";
import { useProblemText } from "./problem-text";
import { LastRun } from "./run-panel";
import { STRUCTURE_CODES } from "./use-workflow-problems";
import { WebhookAddress } from "./webhook-address";

export type NodePanelProps = {
  node: GraphNode;
  graph: Graph;
  /** This step's problems that show now. */
  problems: Problem[];
  runId: string | null;
  workflowId: string;
  onChange: (change: Partial<GraphNode>) => void;
  onLeave: (setting: string) => void;
  onDelete: () => void;
};

/** The selected step's title, settings, and last run (spec P4-06, items 3 and 6). */
export function NodePanel(props: NodePanelProps) {
  const { t } = useTranslation();
  const text = useProblemText();
  const { node } = props;
  const [tab, setTab] = useState<"settings" | "run">("settings");
  const issueOf = (setting: string): FieldIssue => {
    const found = props.problems.find((problem) => problem.setting === setting);
    return { setting, message: found ? text.message(found) : null };
  };
  /** Focus leaving a field (a `data-setting` row) for anything outside it: that setting was left. */
  const onBlur = (event: FocusEvent<HTMLElement>) => {
    const field = (event.target as HTMLElement).closest<HTMLElement>("[data-setting]");
    const next = event.relatedTarget;
    if (!field?.dataset.setting || (next instanceof Node && field.contains(next))) return;
    // Opening a field's own list (a select's options) moves focus into its popup: that is not leaving the field.
    if (field.querySelector('[aria-expanded="true"]')) return;
    props.onLeave(field.dataset.setting);
  };
  const general = props.problems.filter(
    (problem) => !problem.setting || STRUCTURE_CODES.has(problem.code),
  );
  return (
    <aside
      onBlur={onBlur}
      className="nokey flex min-h-0 h-full w-full shrink-0 flex-col gap-4 overflow-y-auto overscroll-contain border-l border-border bg-surface p-4 pb-24 *:shrink-0"
    >
      <div className="flex flex-col gap-1.5">
        <Input
          aria-label={t("workflows.nodeTitle")}
          placeholder={t(`workflows.nodes.${node.type}`)}
          value={node.title}
          onChange={(event) => props.onChange({ title: event.target.value })}
        />
        <div className="flex items-center justify-between gap-2">
          <code className="text-xs text-muted">{node.key}</code>
          {node.type === "start" ? null : (
            <Button variant="ghost" className="h-7 px-2 text-danger" onClick={props.onDelete}>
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
        <LeaveSettingContext.Provider value={props.onLeave}>
          {general.map((problem) => (
            <p
              key={`${problem.code}:${problem.setting}`}
              role="alert"
              className="text-xs text-danger"
            >
              {text.message(problem)}
            </p>
          ))}
          <NodeSettings
            key={node.key}
            upstream={props.graph.nodes.filter((n) => upstreamOf(props.graph, node.key).has(n.key))}
            node={node}
            settings={node.settings}
            variables={variablesFor(props.graph, node.key)}
            issueOf={issueOf}
            onChange={(settings) => props.onChange({ settings })}
          />
          {node.type === "start" && node.settings.webhook ? (
            <WebhookAddress workflowId={props.workflowId} />
          ) : null}
        </LeaveSettingContext.Provider>
      ) : (
        <LastRun runId={props.runId} nodeKey={node.key} />
      )}
    </aside>
  );
}
