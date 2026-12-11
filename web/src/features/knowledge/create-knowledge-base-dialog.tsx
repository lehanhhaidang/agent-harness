"use client";

import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, type RoleResponse, useApiErrorText } from "@/shared/api";
import {
  CheckboxField,
  Field,
  FieldControl,
  FormDialog,
  formText,
  TextareaField,
} from "@/shared/ui";

import { useCreateKnowledgeBase, useGrantKnowledgeBaseRoles } from "./knowledge-queries";

/**
 * Quick create: only a name and description. Chunking, reader, embedding, and retrieval take the
 * backend's suggested defaults and can be changed on the base's settings page later.
 * Opened from an app, it also offers that app's roles as readers, pre-ticked when the app has one
 * role, so the new base is readable right away (spec UI-01, knowledge).
 */
export function CreateKnowledgeBaseDialog({
  grantRoles,
  onCreated,
}: {
  grantRoles?: readonly RoleResponse[];
  onCreated?: (kb: KnowledgeBaseResponse) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateKnowledgeBase();
  const grant = useGrantKnowledgeBaseRoles();
  const failure = create.error ?? grant.error;

  return (
    <FormDialog
      label={t("knowledge.create")}
      variant="secondary"
      title={t("knowledge.quickCreate.title")}
      description={t("knowledge.quickCreate.hint")}
      cancelLabel={t("common.cancel")}
      error={failure ? errorText(failure) : null}
      pending={create.isPending || grant.isPending}
      onOpen={() => {
        create.reset();
        grant.reset();
      }}
      onSubmit={(form, close) =>
        create.mutate(
          {
            body: {
              name: formText(form, "name").trim(),
              description: formText(form, "description").trim(),
            },
          },
          {
            onSuccess: (kb) => {
              const done = () => {
                close();
                onCreated?.(kb);
              };
              const roleIds = form.getAll("reader_role_ids").map(String);
              if (!roleIds.length) return done();
              // A failed grant leaves the base created but unreadable; the panel then offers the grant again.
              grant.mutate(
                { path: { kb_id: kb.id }, body: { role_ids: roleIds } },
                { onSettled: done },
              );
            },
          },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} />
      </Field>
      <TextareaField name="description" label={t("knowledge.descriptionField")} maxLength={2000} />
      {grantRoles?.length ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">{t("knowledge.app.grantRoles")}</legend>
          {grantRoles.map((role) => (
            <CheckboxField
              key={role.id}
              name="reader_role_ids"
              value={role.id}
              label={role.name}
              defaultChecked={grantRoles.length === 1}
            />
          ))}
        </fieldset>
      ) : null}
    </FormDialog>
  );
}
