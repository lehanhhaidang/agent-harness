"use client";

import { useTranslation } from "react-i18next";

import { Field, FieldControl, formText, SelectField, TextareaField } from "@/shared/ui";

import { readArguments, type SchemaField } from "./schema-fields";

const PREFIX = "argument:";

/** One input per argument of a tool. */
export function SchemaForm({ fields }: { fields: SchemaField[] }) {
  return fields.map((field) => <ArgumentField key={field.path} field={field} />);
}

export function readSchemaForm(form: FormData, fields: SchemaField[]) {
  const values = Object.fromEntries(
    fields.map((field) => [field.path, formText(form, PREFIX + field.path)]),
  );
  return readArguments(values, fields);
}

function ArgumentField({ field }: { field: SchemaField }) {
  const { t } = useTranslation();
  const name = PREFIX + field.path;
  const label = field.required ? field.path : t("tools.try.optional", { name: field.path });
  const description = field.description || undefined;
  const shared = { name, label, required: field.required };

  if (field.kind === "boolean" || field.kind === "enum") {
    const options =
      field.kind === "enum"
        ? field.options.map((option) => ({ value: option, label: option }))
        : [
            { value: "true", label: t("toolArguments.yes") },
            { value: "false", label: t("toolArguments.no") },
          ];
    const blank = field.required ? [] : [{ value: "", label: t("tools.try.notSet") }];
    const all = [...blank, ...options];
    return (
      <SelectField
        {...shared}
        description={description}
        options={all}
        defaultValue={all[0]?.value ?? ""}
      />
    );
  }
  if (field.kind === "json" || field.kind === "list") {
    const hint = t(field.kind === "json" ? "tools.try.jsonHint" : "tools.try.listHint");
    return (
      <TextareaField
        {...shared}
        rows={3}
        description={description ? `${description} ${hint}` : hint}
      />
    );
  }
  const number = field.kind === "number" || field.kind === "integer";
  return (
    <Field label={label} description={description}>
      <FieldControl
        name={name}
        required={field.required}
        type={number ? "number" : "text"}
        step={number ? "any" : undefined}
        autoComplete="off"
      />
    </Field>
  );
}
