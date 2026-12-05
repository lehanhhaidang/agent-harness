"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DailyUsageResponse, getAppUsageOptions, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { FormError, Panel, SelectField, TableSkeleton } from "@/shared/ui";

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
    <Panel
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
    >
      <FormError>{usage.isError ? errorText(usage.error) : null}</FormError>
      {!usage.data && !usage.isError ? (
        <TableSkeleton rows={4} columns={6} label={t("common.loading")} />
      ) : null}
      {usage.data ? <UsageTable rows={usage.data} /> : null}
    </Panel>
  );
}

function UsageTable({ rows }: { rows: DailyUsageResponse[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  if (rows.length === 0) return <p className="text-sm text-muted">{t("usage.empty")}</p>;
  const total = totalUsage(rows);
  const cells = (row: Omit<DailyUsageResponse, "day">) => (
    <>
      <td className="py-2 text-right">{format.number(row.messages)}</td>
      <td className="py-2 text-right">{format.number(row.failed)}</td>
      <td className="py-2 text-right">{format.number(row.input_tokens)}</td>
      <td className="py-2 text-right">{format.number(row.output_tokens)}</td>
      <td className="py-2 text-right">{format.number(row.cache_read_tokens)}</td>
    </>
  );

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm tabular-nums">
        <thead className="text-muted">
          <tr>
            <th className="py-2 font-medium whitespace-nowrap">{t("usage.day")}</th>
            <th className="py-2 text-right font-medium whitespace-nowrap">{t("usage.messages")}</th>
            <th className="py-2 text-right font-medium whitespace-nowrap">{t("usage.failed")}</th>
            <th className="py-2 text-right font-medium whitespace-nowrap">
              {t("usage.inputTokens")}
            </th>
            <th className="py-2 text-right font-medium whitespace-nowrap">
              {t("usage.outputTokens")}
            </th>
            <th className="py-2 text-right font-medium whitespace-nowrap">
              {t("usage.cachedTokens")}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.day} className="border-t border-border">
              <td className="py-2 whitespace-nowrap">{format.day(row.day)}</td>
              {cells(row)}
            </tr>
          ))}
        </tbody>
        <tfoot className="font-medium">
          <tr className="border-t border-border">
            <th scope="row" className="py-2 text-left">
              {t("usage.total")}
            </th>
            {cells(total)}
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
