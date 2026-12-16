"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields, readModelChoice, useDefaultModelChoice } from "@/features/providers";
import { useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText } from "@/shared/ui";

import { useCreateApp } from "./app-queries";

/**
 * Creates an app that can answer at once: a name, a model (the first configured provider is
 * chosen for the admin), and a `default` role whose starter prompt, in the admin's language, is
 * already published. The admin lands on that prompt (spec UI-01, smart defaults).
 */
export function CreateAppDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const create = useCreateApp();
  const model = useDefaultModelChoice();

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
          {
            body: {
              name: formText(form, "name"),
              model: readModelChoice(form),
              starter_prompt: t("apps.starterPrompt", { appName: formText(form, "name").trim() }),
            },
          },
          { onSuccess: (app) => router.push(`/agents/${app.id}/roles`) },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} />
      </Field>
      <ModelChoiceFields value={model} emptyLabel={t("model.none")} />
    </FormDialog>
  );
}
