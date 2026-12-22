"use client";

import { useTranslation } from "react-i18next";

import {
  type DocumentResponse,
  type KnowledgeBaseResponse,
  type PropertyFieldBody,
  useApiErrorText,
} from "@/shared/api";
import { CheckboxField, Field, FieldControl, FormDialog, formChecked, formText } from "@/shared/ui";

import { useSetDocumentProperties } from "../knowledge-queries";
import { readPropertyValue } from "./property-values";

type Values = Record<string, string | number | null>;

const valueName = (field: PropertyFieldBody) => `value:${field.name}`;
const clearName = (field: PropertyFieldBody) => `clear:${field.name}`;

/** One document: the form shows its values, and a blank field has none. */
function readOne(form: FormData, fields: readonly PropertyFieldBody[]): Values {
  return Object.fromEntries(
    fields.map((f) => [f.name, readPropertyValue(formText(form, valueName(f)), f.type)]),
  );
}

/** Several documents: a blank field keeps what each has, unless it is cleared. */
function readMany(form: FormData, fields: readonly PropertyFieldBody[]): Values {
  const values: Values = {};
  for (const field of fields) {
    const value = readPropertyValue(formText(form, valueName(field)), field.type);
    if (formChecked(form, clearName(field))) values[field.name] = null;
    else if (value !== null) values[field.name] = value;
  }
  return values;
}

/** The properties of one document, or one change for several. */
export function DocumentPropertiesDialog({
  kb,
  documents,
  onSaved,
}: {
  kb: KnowledgeBaseResponse;
  documents: readonly DocumentResponse[];
  onSaved?: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const save = useSetDocumentProperties(kb.id);
  const [first] = documents;
  const single = documents.length === 1 ? first : undefined;

  return (
    <FormDialog
      label={
        single
          ? t("knowledge.properties.title")
          : t("knowledge.properties.editSelected", { count: documents.length })
      }
      submitLabel={t("common.save")}
      variant="secondary"
      title={
        single
          ? t("knowledge.properties.titleFor", { name: single.name })
          : t("knowledge.properties.editSelected", { count: documents.length })
      }
      description={
        single ? t("knowledge.properties.oneHint") : t("knowledge.properties.selectedHint")
      }
      cancelLabel={t("common.cancel")}
      error={save.isError ? errorText(save.error) : null}
      pending={save.isPending}
      onOpen={save.reset}
      onSubmit={(form, close) => {
        const values = single
          ? readOne(form, kb.property_fields)
          : readMany(form, kb.property_fields);
        save.mutate(
          {
            path: { kb_id: kb.id },
            body: { document_ids: documents.map((doc) => doc.id), values },
          },
          {
            onSuccess: () => {
              close();
              onSaved?.();
            },
          },
        );
      }}
    >
      {kb.property_fields.map((field) => (
        <div key={field.name} className="flex flex-col gap-2">
          <Field label={field.name}>
            <FieldControl
              name={valueName(field)}
              type={field.type}
              step={field.type === "number" ? "any" : undefined}
              maxLength={field.type === "text" ? 200 : undefined}
              defaultValue={single?.properties[field.name] ?? ""}
            />
          </Field>
          {single ? null : (
            <CheckboxField name={clearName(field)} label={t("knowledge.properties.clearValue")} />
          )}
        </div>
      ))}
    </FormDialog>
  );
}
