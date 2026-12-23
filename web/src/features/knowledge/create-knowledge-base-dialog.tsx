"use client";

import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText, TextareaField } from "@/shared/ui";

import { useCreateKnowledgeBase, useNewBaseEmbedding } from "./knowledge-queries";

/**
 * Quick create: only a name and description. The embedding is the one the wizard starts with; chunking
 * and reader take the backend's suggested defaults. All can be changed on the base's settings page later.
 */
export function CreateKnowledgeBaseDialog({
  onCreated,
}: {
  onCreated?: (kb: KnowledgeBaseResponse) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateKnowledgeBase();
  const { ready, embedding } = useNewBaseEmbedding();

  return (
    <FormDialog
      label={t("knowledge.create")}
      variant="secondary"
      title={t("knowledge.quickCreate.title")}
      description={t("knowledge.quickCreate.hint")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending || !ready}
      onOpen={create.reset}
      onSubmit={(form, close) =>
        create.mutate(
          {
            body: {
              name: formText(form, "name").trim(),
              description: formText(form, "description").trim(),
              embedding,
            },
          },
          {
            onSuccess: (kb) => {
              close();
              onCreated?.(kb);
            },
          },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} />
      </Field>
      <TextareaField name="description" label={t("knowledge.descriptionField")} maxLength={2000} />
    </FormDialog>
  );
}
