"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText, SelectField } from "@/shared/ui";

import { useAddMember } from "./members-queries";

type AddableRole = "admin" | "member";

/** Creates an account with a first password. The owner adds admins or members; admins add members. */
export function AddMemberDialog({ canAddAdmins }: { canAddAdmins: boolean }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const addMember = useAddMember();
  const roles: { value: AddableRole; label: string }[] = [
    ...(canAddAdmins ? [{ value: "admin" as const, label: t("members.admin") }] : []),
    { value: "member", label: t("members.member") },
  ];

  return (
    <FormDialog
      label={t("members.add")}
      title={t("members.addTitle")}
      description={t("members.addDescription")}
      cancelLabel={t("common.cancel")}
      error={addMember.isError ? errorText(addMember.error) : null}
      pending={addMember.isPending}
      onOpen={addMember.reset}
      onSubmit={(form, close) =>
        addMember.mutate(
          {
            body: {
              name: formText(form, "name"),
              email: formText(form, "email"),
              password: formText(form, "password"),
              role: formText(form, "role") === "admin" ? "admin" : "member",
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
      <SelectField
        name="role"
        label={t("members.role")}
        description={t("members.roleHint")}
        defaultValue={canAddAdmins ? "admin" : "member"}
        options={roles}
        required
      />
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
