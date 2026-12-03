"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText } from "@/shared/ui";

import { useCreateApp } from "./app-queries";

/** Creates an app from a name; the rest is configured on the app's page. */
export function CreateAppDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const create = useCreateApp();

  return (
    <FormDialog
      label={t("apps.create")}
      title={t("apps.createTitle")}
      description={t("apps.createDescription")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form) =>
        create.mutate(
          { body: { name: formText(form, "name") } },
          { onSuccess: (app) => router.push(`/apps/${app.id}`) },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} />
      </Field>
    </FormDialog>
  );
}
