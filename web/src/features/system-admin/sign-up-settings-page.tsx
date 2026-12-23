"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { type SignUpSettings, useApiErrorText } from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  formText,
  PageHeader,
  Panel,
  PanelSkeleton,
  Switch,
  useToast,
} from "@/shared/ui";

import { useSaveSignUpSettings, useSignUpSettings } from "./system-queries";

/** Whether strangers may create an account with a workspace of their own. */
export function SignUpSettingsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const settings = useSignUpSettings();

  return (
    <>
      <PageHeader title={t("system.signUp.title")} description={t("system.signUp.description")} />
      <FormError>{settings.isError ? errorText(settings.error) : null}</FormError>
      {!settings.data && !settings.isError ? <PanelSkeleton label={t("common.loading")} /> : null}
      {settings.data ? <SignUpForm settings={settings.data} /> : null}
    </>
  );
}

function SignUpForm({ settings }: { settings: SignUpSettings }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveSignUpSettings();
  const [enabled, setEnabled] = useState(settings.enabled ?? false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const limit = Number(formText(new FormData(event.currentTarget), "max_per_ip_per_hour"));
    save.mutate(
      { body: { enabled, max_per_ip_per_hour: limit } },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  return (
    <Panel>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <label className="flex items-center gap-3 text-sm font-medium">
          <Switch checked={enabled} onCheckedChange={setEnabled} />
          {t("system.signUp.enabled")}
        </label>
        <p className="text-xs text-muted">{t("system.signUp.warning")}</p>
        <Field label={t("system.signUp.limit")} description={t("system.signUp.limitHint")}>
          <FieldControl
            name="max_per_ip_per_hour"
            type="number"
            min={0}
            max={10_000}
            required
            defaultValue={settings.max_per_ip_per_hour}
          />
        </Field>
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
