"use client";

import { useTranslation } from "react-i18next";

import type { EvaluationDetailResponse } from "@/shared/api";
import { cx, ListCard } from "@/shared/ui";

import { VARIANT_NAMES } from "./evaluation-style";
import { CELL, HEAD } from "./score-table";

/** How many answers met each criterion and, for two variants, where only one of them did. */
export function CriteriaTable({ evaluation }: { evaluation: EvaluationDetailResponse }) {
  const { t } = useTranslation();
  const { criteria, criteria_comparison: comparison, variants } = evaluation;
  const counted = variants[0]?.verdicts ?? [];
  if (counted.length === 0) return null;
  const compares = variants.length > 1;
  return (
    <ListCard>
      <div className="overflow-x-scroll">
        <table className="w-full text-left text-sm tabular-nums">
          <thead className="border-b border-border bg-background/40 text-xs text-muted">
            <tr>
              <th className="px-4 py-2.5 font-medium">{t("evaluation.new.criteria")}</th>
              {variants.map((variant, index) => (
                <th key={index} className={HEAD}>
                  {compares ? `${VARIANT_NAMES[index]} · ` : null}
                  {variant.model.model}
                </th>
              ))}
              {compares ? <th className={HEAD}>{t("evaluation.result.byQuestion")}</th> : null}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {counted.map(({ criterion }, row) => (
              <tr key={row}>
                <th scope="row" className="min-w-56 px-4 py-2.5 font-normal break-words">
                  {criterion === null
                    ? t("evaluation.result.ofQuestions")
                    : (criteria[criterion] ?? "–")}
                </th>
                {variants.map((variant, index) => (
                  <td key={index} className={cx(CELL, "whitespace-nowrap")}>
                    {variant.verdicts[row]?.judged
                      ? t("evaluation.result.passed", {
                          passed: variant.verdicts[row].passed,
                          judged: variant.verdicts[row].judged,
                        })
                      : "–"}
                  </td>
                ))}
                {comparison[row] ? (
                  <td className={cx(CELL, "text-xs whitespace-nowrap text-muted")}>
                    {t("evaluation.result.verdictCounts", {
                      better: comparison[row].better,
                      worse: comparison[row].worse,
                      same: comparison[row].same,
                    })}
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </ListCard>
  );
}
