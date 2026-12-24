"use client";

import { Trash2 } from "lucide-react";
import { type FocusEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

import type { Problem } from "./checks";
import { type FieldIssue, LeaveSettingContext } from "./field-issues";
import {
  type Graph,
  type GraphNode,
  isContainer,
  upstreamOf,
  variablesFor,
  variablesInside,
} from "./graph";
import { NewestSoFar } from "./newest-so-far";
import { PlainSetting } from "./node-fields";
import { NodeSettings } from "./node-settings";
import { useProblemText } from "./problem-text";
import { STRUCTURE_CODES } from "./use-workflow-problems";
import { FormAddress } from "./form-address";
import { byMark } from "./transform-config";
import { WebhookAddress } from "./webhook-address";
import { EventStreamState } from "./event-stream";
import { WorkflowBots } from "./workflow-chat";

export type NodePanelProps = {
  node: GraphNode;
  graph: Graph;
  /** This step's problems that show now. */
  problems: Problem[];
  workflowId: string;
  onChange: (change: Partial<GraphNode>) => void;
  onLeave: (setting: string) => void;
  onDelete: () => void;
};

/** The selected step's title and settings. */
export function NodePanel(props: NodePanelProps) {
  const { t } = useTranslation();
  const text = useProblemText();
  const { node } = props;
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
        <PlainSetting
          label={t("workflows.nodeTitle")}
          placeholder={t(`workflows.nodes.${node.type}`)}
          value={node.title}
          onChange={(title) => props.onChange({ title })}
        />
        <div className="flex items-center justify-between gap-2">
          <span className="min-w-0 text-xs break-words text-muted">
            {t(`workflows.nodes.${node.type}`)} · <code>{node.key}</code>
          </span>
          <Button variant="ghost" className="h-7 px-2 text-danger" onClick={props.onDelete}>
            <Trash2 size={14} aria-hidden="true" />
            {t("workflows.deleteStep")}
          </Button>
        </div>
      </div>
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
          inside={isContainer(node) ? variablesInside(props.graph, node) : undefined}
          issueOf={issueOf}
          onChange={(settings) => props.onChange({ settings })}
        />
        {node.type === "remove_duplicates" && byMark(node.settings) ? (
          <NewestSoFar workflowId={props.workflowId} node={node.key} />
        ) : null}
        {node.type === "start" && node.settings.webhook ? (
          <WebhookAddress workflowId={props.workflowId} />
        ) : null}
        {node.type === "start" && node.settings.sse ? (
          <EventStreamState workflowId={props.workflowId} />
        ) : null}
        {node.type === "start" && node.settings.chat ? (
          <WorkflowBots workflowId={props.workflowId} />
        ) : null}
        {node.type === "start" && node.settings.form ? (
          <FormAddress workflowId={props.workflowId} />
        ) : null}
      </LeaveSettingContext.Provider>
    </aside>
  );
}
