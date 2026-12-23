"use client";

import { useTranslation } from "react-i18next";

import type { MetricGroup, MetricName, MetricResponse } from "@/shared/api";
import { Checkbox } from "@/shared/ui";

const GROUPS: readonly MetricGroup[] = ["answer", "retrieval"];

/** The metrics to score, grouped by what they look at. Those that need an expected answer are off without one. */
export function MetricFields({
  metrics,
  chosen,
  hasExpectedAnswers,
  onChange,
}: {
  metrics: readonly MetricResponse[];
  chosen: readonly MetricName[];
  hasExpectedAnswers: boolean;
  onChange: (chosen: MetricName[]) => void;
}) {
  const { t } = useTranslation();
  return GROUPS.map((group) => (
    <fieldset key={group} className="flex flex-col gap-3">
      <legend className="mb-2 text-sm font-medium">{t(`evaluation.groups.${group}`)}</legend>
      {metrics
        .filter((metric) => metric.group === group)
        .map((metric) => {
          const off = metric.needs_expected_answer && !hasExpectedAnswers;
          return (
            <label
              key={metric.name}
              className="group/checkbox flex cursor-pointer items-start gap-2.5 text-sm has-data-disabled:cursor-not-allowed has-data-disabled:opacity-60"
            >
              <Checkbox
                className="mt-0.5"
                checked={!off && chosen.includes(metric.name)}
                disabled={off}
                onCheckedChange={(checked) =>
                  onChange(
                    checked
                      ? [...chosen, metric.name]
                      : chosen.filter((name) => name !== metric.name),
                  )
                }
              />
              <span className="flex flex-col gap-0.5">
                <span>{t(`evaluation.metrics.${metric.name}.name`)}</span>
                <span className="text-xs text-muted">
                  {t(`evaluation.metrics.${metric.name}.hint`)}
                  {off ? ` ${t("evaluation.new.needsExpected")}` : null}
                </span>
              </span>
            </label>
          );
        })}
    </fieldset>
  ));
}
