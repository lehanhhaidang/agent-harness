"use client";

import { useTranslation } from "react-i18next";

import type { EvaluationDetailResponse, MetricComparisonResponse } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { cx, ListCard } from "@/shared/ui";

import { scoreText, VARIANT_NAMES } from "./evaluation-style";

export const HEAD = "px-4 py-2.5 text-right font-medium whitespace-nowrap";
export const CELL = "px-4 py-2.5 text-right";

/** The mean of each metric per variant and, for two variants, how the second did against the first. */
export function ScoreTable({ evaluation }: { evaluation: EvaluationDetailResponse }) {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const { variants, comparison, metrics } = evaluation;
  const compares = variants.length > 1;
  return (
    <ListCard>
      <div className="overflow-x-scroll">
        <table className="w-full text-left text-sm tabular-nums">
          <thead className="border-b border-border bg-background/40 text-xs text-muted">
            <tr>
              <th className="px-4 py-2.5 font-medium">
                {metrics.length > 0 ? t("evaluation.result.metric") : t("evaluation.result.usage")}
              </th>
              {variants.map((variant, index) => (
                <th key={index} className={HEAD}>
                  {compares ? `${VARIANT_NAMES[index]} · ` : null}
                  {variant.model.model}
                </th>
              ))}
              {compares ? (
                <>
                  <th className={HEAD}>
                    {metrics.length > 0 ? t("evaluation.result.difference") : null}
                  </th>
                  <th className={HEAD}>
                    {metrics.length > 0 ? t("evaluation.result.byQuestion") : null}
                  </th>
                </>
              ) : null}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {metrics.map((metric, row) => (
              <tr key={metric}>
                <th scope="row" className="px-4 py-2.5 font-normal">
                  {t(`evaluation.metrics.${metric}.name`)}
                </th>
                {variants.map((variant, index) => {
                  const mean = variant.means[row];
                  return (
                    <td key={index} className={CELL}>
                      <span className="font-medium">
                        {mean?.mean == null ? "–" : scoreText(mean.mean, i18n.language)}
                      </span>
                      <span className="ml-2 text-xs text-muted">
                        {t("evaluation.result.scored", { count: mean?.scored ?? 0 })}
                      </span>
                    </td>
                  );
                })}
                {comparison[row] ? <ComparisonCells comparison={comparison[row]} /> : null}
              </tr>
            ))}
            <tr className="text-muted">
              <th scope="row" className="px-4 py-2.5 font-normal">
                {t("evaluation.result.tokens")}
              </th>
              {variants.map((variant, index) => (
                <td key={index} className={CELL}>
                  {format.number(variant.input_tokens + variant.output_tokens)}
                </td>
              ))}
              {compares ? <td colSpan={2} /> : null}
            </tr>
            <tr className="text-muted">
              <th scope="row" className="px-4 py-2.5 font-normal">
                {t("evaluation.result.latency")}
              </th>
              {variants.map((variant, index) => (
                <td key={index} className={CELL}>
                  {variant.mean_latency_ms == null
                    ? "–"
                    : t("evaluation.result.seconds", {
                        value: format.number(Math.round(variant.mean_latency_ms / 100) / 10),
                      })}
                </td>
              ))}
              {compares ? <td colSpan={2} /> : null}
            </tr>
          </tbody>
        </table>
      </div>
    </ListCard>
  );
}

function ComparisonCells({ comparison }: { comparison: MetricComparisonResponse }) {
  const { t, i18n } = useTranslation();
  const { difference, better, worse, same } = comparison;
  const shown = difference == null ? 0 : Math.round(difference * 100);
  return (
    <>
      <td
        className={cx(CELL, "font-medium", shown > 0 && "text-success", shown < 0 && "text-danger")}
      >
        {difference == null ? "–" : scoreText(difference, i18n.language, true)}
      </td>
      <td className={cx(CELL, "text-xs whitespace-nowrap text-muted")}>
        {t("evaluation.result.counts", { better, worse, same })}
      </td>
    </>
  );
}
