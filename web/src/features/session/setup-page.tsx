"use client";

import { redirect, useRouter } from "next/navigation";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FieldSkeleton,
  FormError,
  formOptionalText,
  formText,
  Skeleton,
} from "@/shared/ui";

import { AuthCard } from "./auth-card";
import { useRunSetup, useSetupStatus } from "./session-queries";

/** First-run form that creates the workspace and its owner. */
export function SetupPage() {
  const { t } = useTranslation();
  const status = useSetupStatus();

  if (status.data?.done) redirect("/sign-in");

  return (
    <AuthCard title={t("setup.title")} description={t("setup.description")}>
      {!status.data && !status.isError ? (
        <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-4">
          <FieldSkeleton label={t("setup.workspaceName")} />
          <FieldSkeleton label={t("fields.name")} />
          <FieldSkeleton label={t("fields.email")} />
          <FieldSkeleton label={t("fields.password")} description={t("fields.passwordHint")} />
          <Skeleton className="h-9 w-full" />
        </div>
      ) : (
        <SetupForm initPasswordRequired={Boolean(status.data?.init_password_required)} />
      )}
    </AuthCard>
  );
}

function SetupForm({ initPasswordRequired }: { initPasswordRequired: boolean }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const setup = useRunSetup();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setup.mutate(
      {
        body: {
          workspace_name: formText(form, "workspace_name"),
          name: formText(form, "name"),
          email: formText(form, "email"),
          password: formText(form, "password"),
          init_password: formOptionalText(form, "init_password"),
        },
      },
      { onSuccess: () => router.replace("/sign-in") },
    );
  }

  return (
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
      {initPasswordRequired ? (
        <Field label={t("setup.initPassword")} description={t("setup.initPasswordHint")}>
          <FieldControl name="init_password" type="password" required />
        </Field>
      ) : null}
      <FormError>{setup.isError ? errorText(setup.error) : null}</FormError>
      <Button type="submit" disabled={setup.isPending}>
        {t("setup.submit")}
      </Button>
    </form>
  );
}
