"use client";

import { Plus, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import {
  apiErrorCode,
  type KnowledgeBaseResponse,
  type PropertyFieldBody,
  type PropertyType,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  IconButton,
  Panel,
  SelectField,
  useSaveIndicator,
} from "@/shared/ui";

import { useSetPropertyFields } from "../knowledge-queries";

const MAX_FIELDS = 20;
const TYPES: PropertyType[] = ["text", "number", "date"];
const fieldInUse = z.object({ field: z.string(), used_by: z.array(z.string()) });

type FieldDraft = PropertyFieldBody & { key: number; saved: boolean };

/** Which properties the base's documents may have. Saved on its own: it never indexes anything again. */
export function PropertyFieldsPanel({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const indicator = useSaveIndicator();
  // The form starts over when a save changes the fields, so the request and its state live here.
  const save = useSetPropertyFields();

  function submit(fields: PropertyFieldBody[]) {
    indicator.markSaving();
    save.mutate(
      { path: { kb_id: kb.id }, body: { fields } },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
  }

  return (
    <Panel
      title={t("knowledge.properties.fields")}
      description={t("knowledge.properties.fieldsHint")}
      saveState={indicator.status}
      savingLabel={t("common.saving")}
      savedLabel={t("common.saved")}
    >
      <PropertyFieldsForm
        key={JSON.stringify(kb.property_fields)}
        fields={kb.property_fields}
        error={save.isError ? save.error : null}
        pending={save.isPending}
        onSubmit={submit}
      />
    </Panel>
  );
}

function PropertyFieldsForm({
  fields,
  error,
  pending,
  onSubmit,
}: {
  fields: readonly PropertyFieldBody[];
  error: unknown;
  pending: boolean;
  onSubmit: (fields: PropertyFieldBody[]) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [drafts, setDrafts] = useState<FieldDraft[]>(() =>
    fields.map((field, key) => ({ ...field, key, saved: true })),
  );
  const [nextKey, setNextKey] = useState(drafts.length);
  const kept = new Set(drafts.filter((d) => d.saved).map((d) => d.name));
  const removed = fields.filter((f) => !kept.has(f.name)).map((f) => f.name);
  const dirty = removed.length > 0 || drafts.some((d) => !d.saved);

  function change(key: number, patch: Partial<PropertyFieldBody>) {
    setDrafts(drafts.map((d) => (d.key === key ? { ...d, ...patch } : d)));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit(drafts.map(({ name, type }) => ({ name, type })));
  }

  function problem(): string {
    const inUse = fieldInUse.safeParse(error);
    if (apiErrorCode(error) !== "property_field_in_use" || !inUse.success) return errorText(error);
    return t("knowledge.properties.fieldInUse", {
      field: inUse.data.field,
      agents: inUse.data.used_by.join(", "),
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      {drafts.length > 0 ? (
        <ul className="flex flex-col gap-3">
          {drafts.map((draft) => (
            <li key={draft.key} className="flex max-w-2xl items-end gap-2">
              <Field label={t("fields.name")} className="min-w-0 flex-1">
                <FieldControl
                  required
                  pattern="[a-z][a-z0-9_]{0,39}"
                  title={t("knowledge.properties.nameRule")}
                  placeholder="effective_to"
                  disabled={draft.saved}
                  value={draft.name}
                  onChange={(event) => change(draft.key, { name: event.target.value })}
                />
              </Field>
              <SelectField
                className="w-36"
                label={t("knowledge.properties.type")}
                disabled={draft.saved}
                value={draft.type}
                onValueChange={(type) => change(draft.key, { type: type as PropertyType })}
                options={TYPES.map((type) => ({
                  value: type,
                  label: t(`knowledge.properties.types.${type}`),
                }))}
              />
              <IconButton
                variant="danger"
                label={t("knowledge.properties.removeField", { name: draft.name })}
                onClick={() => setDrafts(drafts.filter((d) => d.key !== draft.key))}
              >
                <Trash2 size={16} aria-hidden="true" />
              </IconButton>
            </li>
          ))}
        </ul>
      ) : null}
      {removed.length > 0 ? (
        <p role="status" className="text-sm text-warning">
          {t("knowledge.properties.removeWarning", { names: removed.join(", ") })}
        </p>
      ) : null}
      <FormError>{error ? problem() : null}</FormError>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          disabled={drafts.length >= MAX_FIELDS}
          onClick={() => {
            setDrafts([...drafts, { key: nextKey, name: "", type: "text", saved: false }]);
            setNextKey(nextKey + 1);
          }}
        >
          <Plus size={14} aria-hidden="true" />
          {t("knowledge.properties.addField")}
        </Button>
        {dirty ? (
          <Button type="submit" disabled={pending}>
            {t("common.save")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}
