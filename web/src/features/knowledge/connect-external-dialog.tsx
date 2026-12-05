"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import {
  Field,
  FieldControl,
  FieldSkeleton,
  FormDialog,
  formText,
  SelectField,
  TextareaField,
} from "@/shared/ui";

import { useCreateKnowledgeBase, useExternalApis } from "./knowledge-queries";

/** Create an external knowledge base: a connection plus the service's own knowledge id. */
export function ConnectExternalDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const create = useCreateKnowledgeBase();
  const apis = useExternalApis();

  return (
    <FormDialog
      label={t("knowledge.external.connect")}
      title={t("knowledge.external.connectTitle")}
      description={t("knowledge.external.connectHint")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form) =>
        create.mutate(
          {
            body: {
              name: formText(form, "name").trim(),
              description: formText(form, "description").trim(),
              external: {
                api_id: formText(form, "api_id"),
                knowledge_id: formText(form, "knowledge_id").trim(),
              },
            },
          },
          { onSuccess: (kb) => router.push(`/knowledge/${kb.id}/settings`) },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} />
      </Field>
      <TextareaField name="description" label={t("knowledge.descriptionField")} maxLength={2000} />
      {!apis.data && !apis.isError ? (
        <FieldSkeleton label={t("knowledge.external.connection")} />
      ) : (
        <SelectField
          key={apis.data?.[0]?.id ?? "empty"}
          name="api_id"
          label={t("knowledge.external.connection")}
          defaultValue={apis.data?.[0]?.id ?? ""}
          options={
            apis.data?.length
              ? apis.data.map((api) => ({ value: api.id, label: api.name }))
              : [{ value: "", label: t("knowledge.external.noConnections") }]
          }
          required
        />
      )}
      <Field
        label={t("knowledge.external.knowledgeId")}
        description={t("knowledge.external.knowledgeIdHint")}
      >
        <FieldControl name="knowledge_id" required maxLength={512} />
      </Field>
    </FormDialog>
  );
}
