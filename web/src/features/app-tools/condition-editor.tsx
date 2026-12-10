"use client";

import { useTranslation } from "react-i18next";

import type { SchemaField } from "@/features/tools";
import type { RuleOperator } from "@/shared/api";
import { Button, Field, FieldControl, SelectField } from "@/shared/ui";

import { type ModeDraft, needsValue, operatorsFor, type RuleDraft } from "./conditions";

/** When a role's calls need approval: always, or only when rules about the arguments match. */
export function ConditionEditor({
  draft,
  fields,
  onChange,
}: {
  draft: ModeDraft;
  fields: SchemaField[];
  onChange: (change: Partial<ModeDraft>) => void;
}) {
  const { t } = useTranslation();
  const first = fields[0];

  function setConditional(conditional: boolean) {
    const rules = conditional && !draft.rules.length && first ? [newRule(first, 0)] : draft.rules;
    onChange({ conditional, rules });
  }

  return (
    <div className="flex flex-col gap-3 rounded-control border border-border p-3">
      <SelectField
        label={t("appTools.when")}
        value={draft.conditional ? "only" : "always"}
        onValueChange={(value) => setConditional(value === "only")}
        options={[
          { value: "always", label: t("appTools.always") },
          { value: "only", label: t("appTools.onlyWhen"), disabled: !first },
        ]}
      />
      {draft.conditional ? (
        <>
          <SelectField
            label={t("appTools.match")}
            value={draft.match}
            onValueChange={(value) => onChange({ match: value as ModeDraft["match"] })}
            options={[
              { value: "any", label: t("appTools.matchAny") },
              { value: "all", label: t("appTools.matchAll") },
            ]}
          />
          {draft.rules.map((rule) => (
            <RuleRow
              key={rule.key}
              rule={rule}
              fields={fields}
              onChange={(change) =>
                onChange({
                  rules: draft.rules.map((other) =>
                    other.key === rule.key ? { ...other, ...change } : other,
                  ),
                })
              }
              onRemove={() =>
                onChange({ rules: draft.rules.filter((other) => other.key !== rule.key) })
              }
            />
          ))}
          {first ? (
            <Button
              variant="secondary"
              className="h-8 self-start px-3"
              onClick={() => {
                const key = Math.max(-1, ...draft.rules.map((rule) => rule.key)) + 1;
                onChange({ rules: [...draft.rules, newRule(first, key)] });
              }}
            >
              {t("appTools.addRule")}
            </Button>
          ) : null}
          <p className="text-xs text-muted">{t("appTools.missingArgument")}</p>
        </>
      ) : null}
    </div>
  );
}

function newRule(field: SchemaField, key: number): RuleDraft {
  return { key, argument: field.path, operator: operatorsFor(field)[0] ?? "=", value: "" };
}

function RuleRow({
  rule,
  fields,
  onChange,
  onRemove,
}: {
  rule: RuleDraft;
  fields: SchemaField[];
  onChange: (change: Partial<RuleDraft>) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const field = fields.find((candidate) => candidate.path === rule.argument);
  return (
    <div className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_1fr_auto]">
      <SelectField
        label={t("appTools.argument")}
        value={rule.argument}
        onValueChange={(argument) => {
          const next = fields.find((candidate) => candidate.path === argument);
          const operators = operatorsFor(next);
          const operator = operators.includes(rule.operator) ? rule.operator : operators[0];
          onChange({ argument, operator, value: "" });
        }}
        options={fields.map(({ path }) => ({ value: path, label: path }))}
      />
      <SelectField
        label={t("appTools.operator")}
        value={rule.operator}
        onValueChange={(operator) => onChange({ operator: operator as RuleOperator })}
        options={operatorsFor(field).map((operator) => ({
          value: operator,
          label: /[a-z]/.test(operator) ? t(`appTools.operators.${operator as "in"}`) : operator,
        }))}
      />
      {needsValue(rule.operator) ? (
        <RuleValue rule={rule} field={field} onChange={(value) => onChange({ value })} />
      ) : (
        <span />
      )}
      <Button variant="secondary" className="h-9 px-3" onClick={onRemove}>
        {t("common.remove")}
      </Button>
    </div>
  );
}

function RuleValue({
  rule,
  field,
  onChange,
}: {
  rule: RuleDraft;
  field: SchemaField | undefined;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation();
  const several = rule.operator === "in" || rule.operator === "not_in";
  if (field?.kind === "boolean") {
    return (
      <SelectField
        label={t("appTools.value")}
        value={rule.value || undefined}
        onValueChange={onChange}
        options={[
          { value: "true", label: t("toolArguments.yes") },
          { value: "false", label: t("toolArguments.no") },
        ]}
      />
    );
  }
  return (
    <Field label={t(several ? "appTools.values" : "appTools.value")}>
      <FieldControl value={rule.value} onChange={(event) => onChange(event.target.value)} />
    </Field>
  );
}
