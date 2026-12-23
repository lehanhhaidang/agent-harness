"use client";

import { useTranslation } from "react-i18next";

import type { QuotaUse, WorkspaceUsageResponse } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { cx } from "@/shared/ui";

const ITEMS = [
  "agents",
  "knowledge_bases",
  "documents",
  "storage_bytes",
  "monthly_tokens",
] as const;

/** What a workspace holds, next to its limits. */
export function UsageList({ usage }: { usage: WorkspaceUsageResponse }) {
  const { t } = useTranslation();
  const format = useFormat();

  return (
    <ul className="flex flex-col gap-4">
      {ITEMS.map((item) => (
        <UsageItem
          key={item}
          label={t(`settings.usage.items.${item}`)}
          use={usage[item]}
          format={item === "storage_bytes" ? format.bytes : format.number}
        />
      ))}
    </ul>
  );
}

function UsageItem({
  label,
  use,
  format,
}: {
  label: string;
  use: QuotaUse;
  format: (value: number) => string;
}) {
  const { t } = useTranslation();
  const used = format(use.used);
  const full = use.limit !== null && use.used >= use.limit;

  return (
    <li className="flex flex-col gap-1.5 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="font-medium">{label}</span>
        <span className={full ? "text-danger" : "text-muted"}>
          {use.limit === null
            ? t("settings.usage.unlimited", { used })
            : t("settings.usage.of", { used, limit: format(use.limit) })}
        </span>
      </div>
      {use.limit === null ? null : (
        <div
          role="meter"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={use.limit}
          aria-valuenow={Math.min(use.used, use.limit)}
          className="h-1.5 overflow-hidden rounded-full bg-foreground/8"
        >
          <div
            className={cx("h-full rounded-full", full ? "bg-danger" : "bg-primary")}
            style={{ width: `${Math.min(100, (use.used / use.limit) * 100)}%` }}
          />
        </div>
      )}
    </li>
  );
}
