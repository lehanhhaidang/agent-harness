"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DailyUsageResponse, getAppUsageOptions, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { FormError, ListCard, PageHeader, SelectField, Skeleton, TableSkeleton } from "@/shared/ui";

import { totalUsage } from "./usage-totals";

/** Spans the admin can pick; the backend accepts 1 to 365 days. */
const SPANS = [7, 30, 90] as const;

/** Messages and tokens per day for one app. */
export function UsagePanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [days, setDays] = useState<number>(SPANS[0]);
  const usage = useQuery(getAppUsageOptions({ path: { app_id: appId }, query: { days } }));

  return (
    <>
      <PageHeader
        title={t("usage.title")}
        description={t("usage.description")}
        actions={
          <SelectField
            label={t("usage.span")}
            className="w-40"
            value={String(days)}
            onValueChange={(next) => setDays(Number(next))}
            options={SPANS.map((span) => ({
              value: String(span),
              label: t("usage.lastDays", { count: span }),
            }))}
          />
        }
      />
      <FormError>{usage.isError ? errorText(usage.error) : null}</FormError>
      {!usage.data && !usage.isError ? <UsageSkeleton label={t("common.loading")} /> : null}
      {usage.data ? <UsageContent rows={usage.data} /> : null}
    </>
  );
}

function UsageSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="skeleton-reveal flex flex-col gap-5">
      <div className="grid grid-cols-2 divide-y divide-border overflow-hidden rounded-panel border border-border bg-surface sm:grid-cols-4 sm:divide-x sm:divide-y-0">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="space-y-2 p-4">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-6 w-20" />
          </div>
        ))}
      </div>
      <ListCard className="px-4">
        <TableSkeleton rows={4} columns={5} label={label} />
      </ListCard>
    </div>
  );
}

function UsageContent({ rows }: { rows: DailyUsageResponse[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  if (rows.length === 0) return <p className="text-sm text-muted">{t("usage.empty")}</p>;
  const total = totalUsage(rows);
  const kpis = [
    { label: t("usage.messages"), value: format.number(total.messages) },
    { label: t("usage.inputTokens"), value: format.number(total.input_tokens) },
    { label: t("usage.outputTokens"), value: format.number(total.output_tokens) },
    { label: t("usage.failed"), value: format.number(total.failed) },
  ];
  const cells = (row: Omit<DailyUsageResponse, "day">) => (
    <>
      <td className="px-4 py-2.5 text-right">{format.number(row.messages)}</td>
      <td className="px-4 py-2.5 text-right">{format.number(row.failed)}</td>
      <td className="px-4 py-2.5 text-right text-muted">{format.number(row.input_tokens)}</td>
      <td className="px-4 py-2.5 text-right text-muted">{format.number(row.output_tokens)}</td>
      <td className="px-4 py-2.5 text-right text-muted">{format.number(row.cache_read_tokens)}</td>
    </>
  );

  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-2 divide-y divide-border overflow-hidden rounded-panel border border-border bg-surface sm:grid-cols-4 sm:divide-x sm:divide-y-0">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="p-4">
            <div className="text-xs text-muted">{kpi.label}</div>
            <div className="mt-1 text-lg font-semibold tabular-nums">{kpi.value}</div>
          </div>
        ))}
      </div>

      <ListCard>
        <div className="overflow-x-scroll">
          <table className="w-full text-left text-sm tabular-nums">
            <thead className="border-b border-border bg-background/40 text-xs text-muted">
              <tr>
                <th className="px-4 py-2.5 font-medium whitespace-nowrap">{t("usage.day")}</th>
                <th className="px-4 py-2.5 text-right font-medium whitespace-nowrap">
                  {t("usage.messages")}
                </th>
                <th className="px-4 py-2.5 text-right font-medium whitespace-nowrap">
                  {t("usage.failed")}
                </th>
                <th className="px-4 py-2.5 text-right font-medium whitespace-nowrap">
                  {t("usage.inputTokens")}
                </th>
                <th className="px-4 py-2.5 text-right font-medium whitespace-nowrap">
                  {t("usage.outputTokens")}
                </th>
                <th className="px-4 py-2.5 text-right font-medium whitespace-nowrap">
                  {t("usage.cachedTokens")}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((row) => (
                <tr key={row.day} className="transition-colors hover:bg-foreground/3">
                  <td className="px-4 py-2.5 whitespace-nowrap">{format.day(row.day)}</td>
                  {cells(row)}
                </tr>
              ))}
            </tbody>
            <tfoot className="border-t border-border bg-background/40 font-medium">
              <tr>
                <th scope="row" className="px-4 py-2.5 text-left">
                  {t("usage.total")}
                </th>
                {cells(total)}
              </tr>
            </tfoot>
          </table>
        </div>
      </ListCard>
    </div>
  );
}
