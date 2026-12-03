"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText } from "@/shared/ui";

import { useAddAdmin } from "./members-queries";

/** Owner-only: creates an admin account with a first password. */
export function AddAdminDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const addAdmin = useAddAdmin();

  return (
    <FormDialog
      label={t("members.add")}
      title={t("members.addTitle")}
      description={t("members.addDescription")}
      cancelLabel={t("common.cancel")}
      error={addAdmin.isError ? errorText(addAdmin.error) : null}
      pending={addAdmin.isPending}
      onOpen={addAdmin.reset}
      onSubmit={(form, close) =>
        addAdmin.mutate(
          {
            body: {
              name: formText(form, "name"),
              email: formText(form, "email"),
              password: formText(form, "password"),
            },
          },
          { onSuccess: close },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} />
      </Field>
      <Field label={t("fields.email")}>
        <FieldControl name="email" type="email" required />
      </Field>
      <Field label={t("fields.password")} description={t("fields.passwordHint")}>
        <FieldControl
          name="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          maxLength={128}
        />
      </Field>
    </FormDialog>
  );
}
