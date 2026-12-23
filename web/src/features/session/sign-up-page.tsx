"use client";

import Link from "next/link";
import { redirect, useRouter } from "next/navigation";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Button,
  Field,
  FieldControl,
  FieldSkeleton,
  FormError,
  formText,
  Skeleton,
} from "@/shared/ui";

import { AuthCard } from "./auth-card";
import { safeNextPath } from "./safe-next-path";
import { useSetupStatus, useSignUp } from "./session-queries";

/** Creates an account that owns a new workspace, where the operator allows it (spec P6-02). */
export function SignUpPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const setup = useSetupStatus();
  const signUp = useSignUp();

  if (setup.data?.done === false) redirect(ROUTES.setup);
  if (setup.data?.sign_up_allowed === false) redirect(ROUTES.signIn);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    signUp.mutate(
      {
        body: {
          workspace_name: formText(form, "workspace_name"),
          name: formText(form, "name"),
          email: formText(form, "email"),
          password: formText(form, "password"),
        },
      },
      { onSuccess: () => router.replace(safeNextPath(undefined)) },
    );
  }

  return (
    <AuthCard title={t("signUp.title")} description={t("signUp.description")}>
      {!setup.data && !setup.isError ? (
        <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-4">
          <FieldSkeleton label={t("setup.workspaceName")} />
          <FieldSkeleton label={t("fields.name")} />
          <FieldSkeleton label={t("fields.email")} />
          <FieldSkeleton label={t("fields.password")} description={t("fields.passwordHint")} />
          <Skeleton className="h-9 w-full" />
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4">
          <Field label={t("setup.workspaceName")}>
            <FieldControl name="workspace_name" required maxLength={255} />
          </Field>
          <Field label={t("fields.name")}>
            <FieldControl name="name" autoComplete="name" required maxLength={255} />
          </Field>
          <Field label={t("fields.email")}>
            <FieldControl name="email" type="email" autoComplete="email" required />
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
          <FormError>{signUp.isError ? errorText(signUp.error) : null}</FormError>
          <Button type="submit" disabled={signUp.isPending}>
            {t("signUp.submit")}
          </Button>
        </form>
      )}
      <p className="text-sm text-muted">
        {t("signUp.haveAccount")}{" "}
        <Link href={ROUTES.signIn} className="font-medium text-primary hover:underline">
          {t("signIn.submit")}
        </Link>
      </p>
    </AuthCard>
  );
}
