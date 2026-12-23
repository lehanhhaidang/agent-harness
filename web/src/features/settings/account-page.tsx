"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { NewPasswordField, useCurrentAdmin } from "@/features/session";
import { useApiErrorText } from "@/shared/api";
import { supportedLanguages, useLanguagePreference } from "@/shared/i18n";
import { useThemePreference } from "@/shared/theme";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  formText,
  PageHeader,
  Panel,
  SelectField,
  Switch,
  useToast,
} from "@/shared/ui";

import { NameForm } from "./name-form";
import { useChangePassword, useRenameMe } from "./settings-queries";

/** The signed-in person's own name and password, and how the Admin UI looks in this browser. */
export function AccountPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const admin = useCurrentAdmin();
  const rename = useRenameMe();

  return (
    <>
      <PageHeader title={t("settings.nav.account")} description={admin.email} />
      <Panel title={t("settings.account.profile")}>
        <NameForm
          label={t("fields.name")}
          name={admin.name}
          error={rename.error}
          saving={rename.isPending}
          onSave={(name) =>
            rename.mutate(
              { body: { name } },
              { onSuccess: () => toast.add({ title: t("common.saved") }) },
            )
          }
        />
      </Panel>
      <PasswordPanel />
      <AppearancePanel />
    </>
  );
}

function PasswordPanel() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const change = useChangePassword();
  /** Counts successful changes: a new key empties the field and its ticked rules. */
  const [changes, setChanges] = useState(0);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    change.mutate(
      {
        body: {
          current_password: formText(values, "current_password"),
          new_password: formText(values, "new_password"),
        },
      },
      {
        onSuccess: () => {
          form.reset();
          setChanges((count) => count + 1);
          toast.add({ title: t("settings.account.passwordChanged") });
        },
      },
    );
  }

  return (
    <Panel
      title={t("settings.account.password")}
      description={t("settings.account.passwordDescription")}
    >
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label={t("settings.account.currentPassword")}>
          <FieldControl
            name="current_password"
            type="password"
            autoComplete="current-password"
            required
          />
        </Field>
        <NewPasswordField
          key={changes}
          name="new_password"
          label={t("settings.account.newPassword")}
        />
        <FormError>{change.isError ? errorText(change.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" disabled={change.isPending}>
            {t("settings.account.changePassword")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function AppearancePanel() {
  const { t } = useTranslation();
  const { language, setLanguage } = useLanguagePreference();
  const { resolvedTheme, setPreference } = useThemePreference();

  return (
    <Panel
      title={t("settings.account.appearance")}
      description={t("settings.account.appearanceDescription")}
    >
      <SelectField
        label={t("nav.language")}
        value={language}
        onValueChange={(next) => {
          const chosen = supportedLanguages.find((code) => code === next);
          if (chosen) setLanguage(chosen);
        }}
        options={supportedLanguages.map((code) => ({
          value: code,
          label: t(`settings.account.languages.${code}`),
        }))}
      />
      <label className="flex items-center gap-3 text-sm">
        <Switch
          checked={resolvedTheme === "dark"}
          onCheckedChange={(dark) => setPreference(dark ? "dark" : "light")}
        />
        {t("theme.darkMode")}
      </label>
    </Panel>
  );
}
