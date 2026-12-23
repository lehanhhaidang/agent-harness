"use client";

import { Plus, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { PropertyFieldBody, PropertyOperator, PropertyType } from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  IconButton,
  SelectField,
  TextareaField,
} from "@/shared/ui";

import { type ConditionDraft, needsValue, newDraft, OPERATORS, TODAY } from "./property-values";

const MAX_CONDITIONS = 20;

/** Conditions on document properties, all of which a document must match. The caller owns the drafts. */
export function ConditionsEditor({
  fields,
  drafts,
  onChange,
}: {
  fields: readonly PropertyFieldBody[];
  drafts: readonly ConditionDraft[];
  onChange: (drafts: ConditionDraft[]) => void;
}) {
  const { t } = useTranslation();
  const first = fields[0];
  if (!first) return null;

  return (
    <div className="flex flex-col gap-3">
      {drafts.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.properties.noConditions")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {drafts.map((draft) => (
            <ConditionRow
              key={draft.key}
              fields={fields}
              draft={draft}
              onChange={(next) => onChange(drafts.map((d) => (d.key === next.key ? next : d)))}
              onRemove={() => onChange(drafts.filter((d) => d.key !== draft.key))}
            />
          ))}
        </ul>
      )}
      <div>
        <Button
          variant="secondary"
          disabled={drafts.length >= MAX_CONDITIONS}
          onClick={() => onChange([...drafts, newDraft(first)])}
        >
          <Plus size={14} aria-hidden="true" />
          {t("knowledge.properties.addCondition")}
        </Button>
      </div>
    </div>
  );
}

function ConditionRow({
  fields,
  draft,
  onChange,
  onRemove,
}: {
  fields: readonly PropertyFieldBody[];
  draft: ConditionDraft;
  onChange: (draft: ConditionDraft) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const type = fields.find((field) => field.name === draft.field)?.type ?? "text";

  function changeField(name: string) {
    const field = fields.find((item) => item.name === name);
    if (!field) return;
    onChange(
      field.type === type ? { ...draft, field: name } : { ...newDraft(field), key: draft.key },
    );
  }

  return (
    <li className="flex flex-col gap-3 rounded-control border border-border p-3">
      <div className="flex items-end gap-2">
        <div className="grid min-w-0 flex-1 gap-3 sm:grid-cols-2">
          <SelectField
            label={t("knowledge.properties.field")}
            value={draft.field}
            onValueChange={changeField}
            options={fields.map((field) => ({ value: field.name, label: field.name }))}
          />
          <SelectField
            label={t("knowledge.properties.operator")}
            value={draft.operator}
            onValueChange={(next) => onChange({ ...draft, operator: next as PropertyOperator })}
            options={OPERATORS[type].map((operator) => ({
              value: operator,
              label: t(`knowledge.properties.operators.${operator}`),
            }))}
          />
        </div>
        <IconButton
          variant="danger"
          label={t("knowledge.properties.removeCondition")}
          onClick={onRemove}
        >
          <Trash2 size={16} aria-hidden="true" />
        </IconButton>
      </div>
      {needsValue(draft.operator) ? (
        <>
          <ConditionValue
            type={type}
            draft={draft}
            onChange={(text) => onChange({ ...draft, text })}
          />
          <CheckboxField
            label={t("knowledge.properties.orEmpty")}
            checked={draft.orEmpty}
            onCheckedChange={(orEmpty) => onChange({ ...draft, orEmpty })}
          />
        </>
      ) : null}
    </li>
  );
}

function ConditionValue({
  type,
  draft,
  onChange,
}: {
  type: PropertyType;
  draft: ConditionDraft;
  onChange: (text: string) => void;
}) {
  const { t } = useTranslation();
  const label = t("knowledge.properties.value");
  if (draft.operator === "in") {
    return (
      <TextareaField
        label={label}
        description={t("knowledge.properties.oneValuePerLine")}
        required
        value={draft.text}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  }
  const isToday = type === "date" && draft.text === TODAY;
  return (
    <>
      {type === "date" ? (
        <CheckboxField
          label={t("knowledge.properties.today")}
          checked={isToday}
          onCheckedChange={(checked) => onChange(checked ? TODAY : "")}
        />
      ) : null}
      {isToday ? null : (
        <Field label={label}>
          <FieldControl
            type={type}
            required
            step={type === "number" ? "any" : undefined}
            maxLength={type === "text" ? 200 : undefined}
            value={draft.text}
            onChange={(event) => onChange(event.target.value)}
          />
        </Field>
      )}
    </>
  );
}
