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
import { useSetupStatus, useSignIn } from "./session-queries";

export function SignInPage({ nextPath }: { nextPath?: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const setup = useSetupStatus();
  const signIn = useSignIn();

  if (setup.data?.done === false) redirect("/setup");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    signIn.mutate(
      { body: { email: formText(form, "email"), password: formText(form, "password") } },
      { onSuccess: () => router.replace(safeNextPath(nextPath)) },
    );
  }

  return (
    <AuthCard title={t("signIn.title")} description={t("signIn.description")}>
      {!setup.data && !setup.isError ? (
        <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-4">
          <FieldSkeleton label={t("fields.email")} />
          <FieldSkeleton label={t("fields.password")} />
          <Skeleton className="h-9 w-full" />
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4">
          <Field label={t("fields.email")}>
            <FieldControl name="email" type="email" autoComplete="email" required />
          </Field>
          <Field label={t("fields.password")}>
            <FieldControl
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </Field>
          <FormError>{signIn.isError ? errorText(signIn.error) : null}</FormError>
          <Button type="submit" disabled={signIn.isPending}>
            {t("signIn.submit")}
          </Button>
        </form>
      )}
      {setup.data?.sign_up_allowed ? (
        <p className="text-sm text-muted">
          {t("signIn.noAccount")}{" "}
          <Link href={ROUTES.signUp} className="font-medium text-primary hover:underline">
            {t("signUp.submit")}
          </Link>
        </p>
      ) : null}
    </AuthCard>
  );
}
