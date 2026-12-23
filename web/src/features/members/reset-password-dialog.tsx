"use client";

import { useTranslation } from "react-i18next";

import { NewPasswordField } from "@/features/session";
import { type MemberResponse, useApiErrorText } from "@/shared/api";
import { FormDialog, formText, useToast } from "@/shared/ui";

import { useResetMemberPassword } from "./members-queries";

/** Gives a member who forgot their password a new one. */
export function ResetPasswordDialog({ member }: { member: MemberResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const reset = useResetMemberPassword();

  return (
    <FormDialog
      label={t("members.resetPassword")}
      variant="secondary"
      title={t("members.resetPasswordTitle", { name: member.name })}
      description={t("members.resetPasswordDescription")}
      cancelLabel={t("common.cancel")}
      error={reset.isError ? errorText(reset.error) : null}
      pending={reset.isPending}
      onOpen={reset.reset}
      onSubmit={(form, close) =>
        reset.mutate(
          {
            path: { account_id: member.account_id },
            body: { password: formText(form, "password") },
          },
          {
            onSuccess: () => {
              close();
              toast.add({ title: t("members.passwordReset", { name: member.name }) });
            },
          },
        )
      }
    >
      <NewPasswordField label={t("settings.account.newPassword")} />
    </FormDialog>
  );
}
