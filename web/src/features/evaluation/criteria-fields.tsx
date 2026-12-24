"use client";

import { useTranslation } from "react-i18next";

import { Button, FieldControl, Field } from "@/shared/ui";

import { MAX_CRITERIA, MAX_CRITERION } from "./evaluation-draft";

/** The admin's own criteria, one sentence each, checked on every answer. */
export function CriteriaFields({
  criteria,
  ofQuestions,
  onChange,
}: {
  criteria: readonly string[];
  /** Questions of the chosen set with a criterion of their own. */
  ofQuestions: number;
  onChange: (criteria: string[]) => void;
}) {
  const { t } = useTranslation();
  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-1 text-sm font-medium">{t("evaluation.new.criteria")}</legend>
      <p className="text-xs text-muted">
        {t("evaluation.new.criteriaHint")}
        {ofQuestions > 0
          ? ` ${t("evaluation.new.criteriaOfQuestions", { count: ofQuestions })}`
          : null}
      </p>
      {criteria.map((criterion, index) => (
        <div key={index} className="flex items-end gap-2">
          <Field
            className="min-w-0 flex-1"
            label={t("evaluation.new.criterion", { number: index + 1 })}
          >
            <FieldControl
              value={criterion}
              maxLength={MAX_CRITERION}
              placeholder={index === 0 ? t("evaluation.new.criterionExample") : undefined}
              onChange={(event) =>
                onChange(criteria.map((text, at) => (at === index ? event.target.value : text)))
              }
            />
          </Field>
          <Button
            variant="ghost"
            aria-label={t("evaluation.new.removeCriterion", { number: index + 1 })}
            onClick={() => onChange(criteria.filter((_, at) => at !== index))}
          >
            {t("common.remove")}
          </Button>
        </div>
      ))}
      {criteria.length < MAX_CRITERIA ? (
        <div>
          <Button size="sm" variant="secondary" onClick={() => onChange([...criteria, ""])}>
            {t("evaluation.new.addCriterion")}
          </Button>
        </div>
      ) : null}
    </fieldset>
  );
}
