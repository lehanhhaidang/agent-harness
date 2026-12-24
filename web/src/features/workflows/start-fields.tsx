"use client";

import { useTranslation } from "react-i18next";

import type { FormField, FormSchema } from "@/shared/schema-form";
import { CheckboxField } from "@/shared/ui";

import type { FieldIssue } from "./field-issues";
import { ChoiceSetting, Group, PlainSetting, RowList } from "./node-fields";

/** The kinds of answer the Start form asks for, and the schema of each. */
const KINDS = {
  text: { type: "string" },
  email: { type: "string", format: "email" },
  link: { type: "string", format: "uri" },
  date: { type: "string", format: "date" },
  number: { type: "number" },
  checkbox: { type: "boolean" },
  choice: { type: "string", enum: [] as string[] },
} satisfies Record<string, FormField>;
type Kind = keyof typeof KINDS;
const KIND_NAMES = Object.keys(KINDS) as Kind[];

/** The kind of a field; undefined for one written by hand that the editor has no name for. */
function kindOf(field: FormField): Kind | undefined {
  if (field.enum) return "choice";
  return KIND_NAMES.find(
    (name) =>
      name !== "choice" &&
      KINDS[name].type === field.type &&
      (KINDS[name] as FormField).format === field.format &&
      !field.oneOf,
  );
}

type FieldRow = { name: string; field: FormField; required: boolean };

function rowsOf(schema: Partial<FormSchema> | undefined): FieldRow[] {
  const required = new Set(schema?.required);
  return Object.entries(schema?.properties ?? {}).map(([name, field]) => ({
    name,
    field,
    required: required.has(name),
  }));
}

function schemaOf(rows: FieldRow[]) {
  if (!rows.length) return undefined;
  const required = rows.filter((row) => row.required).map((row) => row.name);
  return {
    type: "object",
    properties: Object.fromEntries(rows.map((row) => [row.name, row.field])),
    ...(required.length ? { required } : {}),
  };
}

function unusedName(rows: FieldRow[]) {
  const used = new Set(rows.map((row) => row.name));
  let number = rows.length + 1;
  while (used.has(`field_${number}`)) number += 1;
  return `field_${number}`;
}

/** The fields a run by hand and the public form ask for. */
export function StartFields({
  schema,
  issue,
  onChange,
  label,
  hint,
}: {
  schema: Partial<FormSchema> | undefined;
  issue: FieldIssue;
  onChange: (schema: ReturnType<typeof schemaOf>) => void;
  /** Of another form than the one Start asks. */
  label?: string;
  hint?: string;
}) {
  const { t } = useTranslation();
  const rows = rowsOf(schema);
  return (
    <Group
      label={label ?? t("workflows.start.inputs")}
      hint={label ? hint : t("workflows.start.inputsHint")}
      issue={issue}
    >
      <RowList
        items={rows}
        blank={(): FieldRow => ({
          name: unusedName(rows),
          field: { type: "string" },
          required: false,
        })}
        onChange={(next) => onChange(schemaOf(next))}
        render={(row, change) => <FieldEditor row={row} rows={rows} onChange={change} />}
      />
    </Group>
  );
}

function FieldEditor({
  row,
  rows,
  onChange,
}: {
  row: FieldRow;
  rows: FieldRow[];
  onChange: (row: FieldRow) => void;
}) {
  const { t } = useTranslation();
  const { field } = row;
  const kind = kindOf(field);
  const text = { title: field.title, description: field.description };
  return (
    <>
      <div className="grid grid-cols-2 gap-2">
        <PlainSetting
          label={t("workflows.start.fieldName")}
          value={row.name}
          // Two fields of one name would become one, so the second keeps its old name.
          onChange={(name) =>
            rows.some((other) => other.name === name) ? undefined : onChange({ ...row, name })
          }
          className="font-mono"
        />
        <PlainSetting
          label={t("workflows.start.fieldLabel")}
          value={field.title ?? ""}
          onChange={(title) => onChange({ ...row, field: { ...field, title: title || undefined } })}
        />
      </div>
      <ChoiceSetting
        label={t("workflows.start.fieldKind")}
        value={kind ?? null}
        options={KIND_NAMES.map((name) => ({
          value: name,
          label: t(`workflows.start.fieldKinds.${name}`),
        }))}
        onChange={(name) => onChange({ ...row, field: { ...text, ...KINDS[name as Kind] } })}
      />
      {kind === "choice" ? (
        <ChoicesSetting
          values={field.enum ?? []}
          onChange={(values) => onChange({ ...row, field: { ...field, enum: values } })}
        />
      ) : null}
      <CheckboxField
        label={t("workflows.start.fieldRequired")}
        checked={row.required}
        onCheckedChange={(required) => onChange({ ...row, required })}
      />
    </>
  );
}

function ChoicesSetting({
  values,
  onChange,
}: {
  values: string[];
  onChange: (values: string[]) => void;
}) {
  const { t } = useTranslation();
  return (
    <Group label={t("workflows.start.fieldChoices")}>
      <RowList
        items={values}
        blank=""
        onChange={onChange}
        render={(value, change, index) => (
          <PlainSetting
            label={t("workflows.start.fieldChoice", { number: index + 1 })}
            value={value}
            onChange={change}
          />
        )}
      />
    </Group>
  );
}
