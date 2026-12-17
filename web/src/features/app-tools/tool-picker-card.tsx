"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import type { AvailableToolResponse } from "@/shared/api";
import { Badge, type BadgeTone, Button, Checkbox, cx } from "@/shared/ui";

/** Tools with a required setting that has no default must be configured before attaching. */
export function needsSetup(tool: AvailableToolResponse): boolean {
  return tool.settings_schema.some((field) => field.required && !field.default);
}

/** Whether a tool can be checked for bulk attach with its suggested policy. */
export function isBulkSelectable(tool: AvailableToolResponse): boolean {
  return !tool.attached && tool.unavailable === null && !needsSetup(tool);
}

function suggestedModeOf(
  tool: AvailableToolResponse,
): "allow" | "approval" | "conditional" | "blocked" {
  return tool.suggested_policy.condition ? "conditional" : tool.suggested_policy.mode;
}

function modeToneOf(mode: ReturnType<typeof suggestedModeOf>): BadgeTone {
  if (mode === "approval" || mode === "conditional") return "warning";
  return "neutral";
}

/** One tool card inside the Agent Add Tool picker grid. */
export function ToolPickerCard({
  tool,
  checked,
  onToggle,
  onConfigure,
}: {
  tool: AvailableToolResponse;
  checked: boolean;
  onToggle: (checked: boolean) => void;
  onConfigure: () => void;
}) {
  const { t } = useTranslation();
  const selectable = isBulkSelectable(tool);
  const setupRequired = !tool.attached && tool.unavailable === null && needsSetup(tool);
  const blocked = tool.attached || tool.unavailable !== null;
  const mode = suggestedModeOf(tool);

  return (
    <div
      className={cx(
        "flex flex-col gap-2 rounded-panel border p-3 transition-[border-color,background-color] duration-150 motion-reduce:transition-none",
        checked ? "border-primary/55 bg-primary/[0.03]" : "border-border bg-surface",
        !checked && !blocked && "hover:border-foreground/20",
        blocked && "bg-background/40 opacity-70",
      )}
    >
      {selectable ? (
        <label className="group/checkbox flex min-w-0 cursor-pointer items-start gap-2.5 select-none">
          <Checkbox
            className="mt-0.5"
            checked={checked}
            onCheckedChange={(value) => onToggle(value === true)}
          />
          <span
            className="min-w-0 flex-1 truncate font-mono text-xs font-medium text-foreground"
            title={tool.tool}
          >
            {tool.tool}
          </span>
        </label>
      ) : (
        <code className="truncate text-xs font-medium text-foreground" title={tool.tool}>
          {tool.tool}
        </code>
      )}
      {tool.description ? (
        <p className="line-clamp-2 text-xs text-muted">{tool.description}</p>
      ) : null}
      <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-1">
        {tool.attached ? <Badge>{t("appTools.alreadyAttached")}</Badge> : null}
        {tool.unavailable ? (
          <Link href="/tools" className="text-xs text-warning hover:underline">
            {t(`appTools.unavailable.${tool.unavailable}`)}
          </Link>
        ) : null}
        {setupRequired ? <Badge tone="warning">{t("appTools.needsSetup")}</Badge> : null}
        {selectable ? <Badge tone={modeToneOf(mode)}>{t(`appTools.modes.${mode}`)}</Badge> : null}
        {selectable || setupRequired ? (
          <Button
            variant={setupRequired ? "secondary" : "ghost"}
            className="ml-auto h-7 px-2 text-xs"
            onClick={onConfigure}
          >
            {t("appTools.configure")}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
