"use client";

import { useTranslation } from "react-i18next";

import type { ListWorkflowRunsData, RunTrigger, WorkflowRunStatus } from "@/shared/api";
import { CompactSelect } from "@/shared/ui";

import { useRunErrorText } from "./problem-text";

export type RunFilter = NonNullable<ListWorkflowRunsData["query"]>;

const STATUSES: WorkflowRunStatus[] = [
  "succeeded",
  "failed",
  "running",
  "waiting",
  "queued",
  "stopped",
  "skipped",
];
const TRIGGERS: RunTrigger[] = [
  "manual",
  "schedule",
  "webhook",
  "form",
  "chat",
  "sse",
  "agent",
  "api",
  "mcp",
  "error",
  "test",
];
const DAYS = [1, 7, 30] as const;
const DAY_MS = 24 * 60 * 60 * 1000;

type RunFiltersProps = {
  value: RunFilter;
  /** Error codes of the runs on screen, to narrow down to one of them. */
  errors: string[];
  onChange: (value: RunFilter) => void;
};

/** Narrows the run list down by status, trigger, age, and error. */
export function RunFilters({ value, errors, onChange }: RunFiltersProps) {
  const { t } = useTranslation();
  const errorText = useRunErrorText();
  const codes = [...new Set(value.error_code ? [value.error_code, ...errors] : errors)];
  // The control is uncontrolled for the age: the filter keeps the moment it was chosen, not the number of days.
  return (
    <div className="grid grid-cols-2 gap-2 border-b border-border p-3">
      <CompactSelect
        label={t("workflows.history.status")}
        value={value.status ?? ""}
        onChange={({ target }) =>
          onChange({ ...value, status: (target.value || undefined) as RunFilter["status"] })
        }
      >
        <option value="">{t("workflows.history.anyStatus")}</option>
        {STATUSES.map((status) => (
          <option key={status} value={status}>
            {t(`workflows.states.${status}`)}
          </option>
        ))}
      </CompactSelect>
      <CompactSelect
        label={t("workflows.history.trigger")}
        value={value.trigger ?? ""}
        onChange={({ target }) =>
          onChange({ ...value, trigger: (target.value || undefined) as RunFilter["trigger"] })
        }
      >
        <option value="">{t("workflows.history.anyTrigger")}</option>
        {TRIGGERS.map((trigger) => (
          <option key={trigger} value={trigger}>
            {t(`workflows.triggers.${trigger}`)}
          </option>
        ))}
      </CompactSelect>
      <CompactSelect
        label={t("workflows.history.age")}
        defaultValue=""
        onChange={({ target }) =>
          onChange({
            ...value,
            since: target.value
              ? new Date(Date.now() - Number(target.value) * DAY_MS).toISOString()
              : undefined,
          })
        }
      >
        <option value="">{t("workflows.history.anyTime")}</option>
        {DAYS.map((days) => (
          <option key={days} value={days}>
            {t("workflows.history.lastDays", { count: days })}
          </option>
        ))}
      </CompactSelect>
      <CompactSelect
        label={t("workflows.history.error")}
        value={value.error_code ?? ""}
        disabled={codes.length === 0}
        onChange={({ target }) => onChange({ ...value, error_code: target.value || undefined })}
      >
        <option value="">{t("workflows.history.anyError")}</option>
        {codes.map((code) => (
          <option key={code} value={code}>
            {errorText({ code })}
          </option>
        ))}
      </CompactSelect>
    </div>
  );
}
