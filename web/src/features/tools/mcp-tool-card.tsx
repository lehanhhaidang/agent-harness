"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { McpToolResponse, McpToolStatus } from "@/shared/api";
import {
  Badge,
  type BadgeTone,
  Button,
  Checkbox,
  CheckboxField,
  cx,
  DialogContent,
  DialogRoot,
} from "@/shared/ui";

import { definitionDiff, type DiffLine } from "./definition-diff";
import { schemaFields } from "./schema-fields";
import { ToolArgumentsTable, ToolHints } from "./tool-row";
import { TryToolButton } from "./try-tool";

const TONES: Record<McpToolStatus, BadgeTone> = {
  approved: "success",
  pending: "warning",
  changed: "danger",
  disabled: "neutral",
  removed: "neutral",
};

function cardBorderClass(checked: boolean, status: McpToolStatus): string {
  if (checked) return "border-primary/55 bg-primary/[0.03]";
  if (status === "changed") return "border-danger/50 bg-surface";
  return "border-border bg-surface hover:border-foreground/20";
}

/** One MCP tool in the review grid: checkbox + summary on the card, full description/diff in a dialog. */
export function McpToolCard({
  tool,
  toolName,
  checked,
  onChange,
}: {
  tool: McpToolResponse;
  toolName: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const description = String(tool.definition.description ?? "");
  const parameters = (tool.definition.inputSchema ?? {}) as { [key: string]: unknown };
  const argCount = schemaFields(parameters).length;
  const changed = Boolean(tool.status === "changed" && tool.approved_definition);
  const triable = {
    name: toolName,
    description,
    parameters,
    source: "mcp" as const,
    hints: tool.hints,
  };

  return (
    <div
      className={cx(
        "flex min-h-36 flex-col gap-2.5 rounded-panel border p-4 transition-[border-color,background-color] duration-150 motion-reduce:transition-none",
        cardBorderClass(checked, tool.status),
      )}
    >
      <div className="flex items-start gap-2.5">
        <label className="group/checkbox flex min-w-0 flex-1 cursor-pointer items-start gap-2.5 select-none">
          <Checkbox
            className="mt-0.5"
            checked={checked}
            onCheckedChange={(value) => onChange(value === true)}
          />
          <span
            className="min-w-0 flex-1 truncate font-mono text-sm font-medium text-foreground"
            title={tool.name}
          >
            {tool.name}
          </span>
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={TONES[tool.status]}>{t(`tools.mcp.toolStatus.${tool.status}`)}</Badge>
        <ToolHints hints={tool.hints} />
      </div>
      {description ? <p className="line-clamp-2 text-xs text-muted">{description}</p> : null}
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1">
        {argCount > 0 ? (
          <span className="text-xs text-muted">{t("tools.arguments", { count: argCount })}</span>
        ) : (
          <span />
        )}
        <div className="ml-auto flex items-center gap-1.5">
          {tool.status === "approved" ? <TryToolButton tool={triable} /> : null}
          <Button
            variant={changed ? "primary" : "ghost"}
            className="h-8 px-2.5 text-xs"
            onClick={() => setOpen(true)}
          >
            {changed ? t("tools.mcp.viewDiff") : t("tools.details")}
          </Button>
        </div>
      </div>
      <McpToolDetailDialog
        open={open}
        onOpenChange={setOpen}
        tool={tool}
        description={description}
        parameters={parameters}
        checked={checked}
        onChange={onChange}
      />
    </div>
  );
}

function McpToolDetailDialog({
  open,
  onOpenChange,
  tool,
  description,
  parameters,
  checked,
  onChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tool: McpToolResponse;
  description: string;
  parameters: { [key: string]: unknown };
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { t } = useTranslation();
  const changed = tool.status === "changed" && tool.approved_definition;
  return (
    <DialogRoot open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title={<code className="text-base">{tool.name}</code>}
        className="sm:max-w-2xl!"
      >
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone={TONES[tool.status]}>{t(`tools.mcp.toolStatus.${tool.status}`)}</Badge>
              <ToolHints hints={tool.hints} />
            </div>
            <CheckboxField
              label={t("tools.mcp.approveThis")}
              checked={checked}
              onCheckedChange={(value) => onChange(value === true)}
            />
          </div>
          {changed && tool.approved_definition ? (
            <DefinitionChange before={tool.approved_definition} after={tool.definition} />
          ) : (
            <p className="text-sm whitespace-pre-wrap text-muted">{description}</p>
          )}
          <ToolArgumentsTable parameters={parameters} defaultOpen />
          <div className="flex justify-end">
            <Button variant="secondary" onClick={() => onOpenChange(false)}>
              {t("tools.try.close")}
            </Button>
          </div>
        </div>
      </DialogContent>
    </DialogRoot>
  );
}

function DefinitionChange({
  before,
  after,
}: {
  before: { [key: string]: unknown };
  after: { [key: string]: unknown };
}) {
  const { t } = useTranslation();
  const diff = definitionDiff(before, after);
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <DiffColumn title={t("tools.mcp.approvedVersion")} lines={diff.before} tone="bg-danger/10" />
      <DiffColumn title={t("tools.mcp.newVersion")} lines={diff.after} tone="bg-success/10" />
    </div>
  );
}

function DiffColumn({ title, lines, tone }: { title: string; lines: DiffLine[]; tone: string }) {
  const { t } = useTranslation();
  return (
    <div className="min-w-0 rounded-control border border-border p-3">
      <h3 className="mb-2 text-xs font-medium text-muted">{title}</h3>
      <div className="flex flex-col text-xs break-words whitespace-pre-wrap">
        {lines.map((line, index) => (
          // Two lines may read the same; their place tells them apart and never changes.
          <span key={index} className={cx("px-1", line.changed && tone)}>
            {line.changed ? <span className="sr-only">{t("tools.mcp.changedLine")} </span> : null}
            {line.text}
          </span>
        ))}
      </div>
    </div>
  );
}
