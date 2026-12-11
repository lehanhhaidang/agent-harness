"use client";

import { useTranslation } from "react-i18next";

import type { SchemaField } from "@/features/tools";
import type { PolicyLimitsResponse, RoleResponse, ToolApprover } from "@/shared/api";
import { Disclosure, Field, FieldControl, SelectField } from "@/shared/ui";

import { ConditionEditor } from "./condition-editor";
import type { ModeDraft } from "./conditions";
import type { PolicyTool } from "./policy-form";

export const MINUTE = 60;

/** True when the tool already has a setting under Advanced, so the section opens by default. */
export function hasAdvancedValues(tool: PolicyTool): boolean {
  return (
    Object.values(tool.modes).some((mode) => Boolean(mode?.condition)) ||
    tool.timeout_seconds != null ||
    tool.calls_per_minute != null ||
    tool.approval_timeout_seconds != null ||
    tool.on_approval_timeout === "approve"
  );
}

/**
 * Approval conditions, approval wait, and call limits, folded inside the policy form.
 * The section stays mounted while closed, so its fields still submit (spec UI-01).
 */
export function AdvancedPolicy({
  tool,
  limits,
  approver,
  fields,
  askingRoles,
  draftOf,
  onDraft,
  open,
  onOpenChange,
}: {
  tool: PolicyTool;
  limits: PolicyLimitsResponse;
  approver: ToolApprover;
  fields: SchemaField[];
  askingRoles: RoleResponse[];
  draftOf: (role: RoleResponse) => ModeDraft;
  onDraft: (roleId: string, change: Partial<ModeDraft>) => void;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  return (
    <Disclosure
      variant="inline"
      title={t("appTools.advanced")}
      description={t("appTools.advancedHint")}
      open={open}
      onOpenChange={onOpenChange}
    >
      {askingRoles.map((role) => (
        <fieldset key={role.id} className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">
            {t("appTools.conditionFor", { role: role.name })}
          </legend>
          <ConditionEditor
            draft={draftOf(role)}
            fields={fields}
            onChange={(change) => onDraft(role.id, change)}
          />
        </fieldset>
      ))}
      {askingRoles.length ? (
        <ApprovalWaitFields tool={tool} limits={limits} approver={approver} />
      ) : null}
      <LimitFields tool={tool} limits={limits} />
    </Disclosure>
  );
}

function ApprovalWaitFields({
  tool,
  limits,
  approver,
}: {
  tool: PolicyTool;
  limits: PolicyLimitsResponse;
  approver: ToolApprover;
}) {
  const { t } = useTranslation();
  const suggested =
    approver === "admin"
      ? limits.admin_approval_timeout_seconds
      : limits.end_user_approval_timeout_seconds;
  const saved = tool.approval_timeout_seconds;
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field
        label={t("appTools.approvalMinutes")}
        description={t("appTools.suggestedUpTo", {
          suggested: suggested / MINUTE,
          max: limits.max_approval_timeout_seconds / MINUTE,
        })}
      >
        <FieldControl
          name="approval_minutes"
          type="number"
          min={1}
          max={limits.max_approval_timeout_seconds / MINUTE}
          defaultValue={saved ? saved / MINUTE : ""}
          placeholder={String(suggested / MINUTE)}
        />
      </Field>
      <SelectField
        name="on_approval_timeout"
        label={t("appTools.onTimeout")}
        defaultValue={tool.on_approval_timeout ?? "reject"}
        options={(["reject", "approve"] as const).map((value) => ({
          value,
          label: t(`appTools.timeoutOutcomes.${value}`),
        }))}
      />
    </div>
  );
}

function LimitFields({ tool, limits }: { tool: PolicyTool; limits: PolicyLimitsResponse }) {
  const { t } = useTranslation();
  const longest =
    tool.source === "app" ? limits.app_tool_timeout_seconds : limits.tool_timeout_seconds;
  const calls = limits.calls_per_minute;
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t("tools.timeout")} description={t("appTools.ownUpTo", { max: longest })}>
        <FieldControl
          name="timeout_seconds"
          type="number"
          min={1}
          max={longest}
          defaultValue={tool.timeout_seconds ?? ""}
        />
      </Field>
      <Field
        label={t("appTools.callsPerMinute")}
        description={calls ? t("tools.upTo", { value: calls }) : t("appTools.noLimit")}
      >
        <FieldControl
          name="calls_per_minute"
          type="number"
          min={1}
          max={calls || undefined}
          defaultValue={tool.calls_per_minute ?? ""}
        />
      </Field>
    </div>
  );
}
