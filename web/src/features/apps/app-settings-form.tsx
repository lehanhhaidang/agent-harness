"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields, readModelChoice } from "@/features/providers";
import { useRoles } from "@/features/roles";
import { type AppResponse, type AppSettingsBody, useApiErrorText } from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  formChecked,
  formLines,
  formOptionalText,
  formText,
  Panel,
  SelectField,
  TextareaField,
  useToast,
} from "@/shared/ui";

import { useUpdateApp } from "./app-queries";

function readSettings(form: FormData): AppSettingsBody {
  return {
    name: formText(form, "name"),
    allowed_origins: formLines(form, "allowed_origins"),
    model: readModelChoice(form),
    anonymous_enabled: formChecked(form, "anonymous_enabled"),
    anonymous_role: formOptionalText(form, "anonymous_role"),
    jwt_issuer: formOptionalText(form, "jwt_issuer"),
    jwt_audience: formOptionalText(form, "jwt_audience"),
    jwks_url: formOptionalText(form, "jwks_url"),
    roles_claim: formText(form, "roles_claim").trim(),
  };
}

/** Name, origins, default model, and how end users are admitted. */
export function AppSettingsForm({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const update = useUpdateApp();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    update.mutate(
      { path: { app_id: app.id }, body: readSettings(new FormData(event.currentTarget)) },
      { onSuccess: () => toast.add({ title: t("apps.saved") }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <Panel title={t("apps.general")}>
        <Field label={t("fields.name")}>
          <FieldControl name="name" required maxLength={255} defaultValue={app.name} />
        </Field>
        <TextareaField
          name="allowed_origins"
          label={t("apps.allowedOrigins")}
          description={t("apps.allowedOriginsHint")}
          defaultValue={app.allowed_origins.join("\n")}
          placeholder="https://example.com"
        />
        <ModelChoiceFields value={app.model} emptyLabel={t("model.none")} />
      </Panel>
      <HostSignIn app={app} />
      <AnonymousAccess app={app} />
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
      <div className="flex justify-end">
        <Button type="submit" disabled={update.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

/** Settings for users who arrive signed in on the host site. */
function HostSignIn({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  return (
    <Panel title={t("apps.hostSignIn")} description={t("apps.hostSignInHint")}>
      <Field label={t("apps.jwksUrl")}>
        <FieldControl name="jwks_url" type="url" defaultValue={app.jwks_url ?? ""} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("apps.jwtIssuer")}>
          <FieldControl name="jwt_issuer" defaultValue={app.jwt_issuer ?? ""} />
        </Field>
        <Field label={t("apps.jwtAudience")}>
          <FieldControl name="jwt_audience" defaultValue={app.jwt_audience ?? ""} />
        </Field>
      </div>
      <Field label={t("apps.rolesClaim")} description={t("apps.rolesClaimHint")}>
        <FieldControl name="roles_claim" required maxLength={64} defaultValue={app.roles_claim} />
      </Field>
    </Panel>
  );
}

function AnonymousAccess({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const roles = useRoles(app.id);
  const current = app.anonymous_role ?? "";
  return (
    <Panel title={t("apps.anonymous")} description={t("apps.anonymousHint")}>
      <CheckboxField
        name="anonymous_enabled"
        label={t("apps.anonymousEnabled")}
        defaultChecked={app.anonymous_enabled}
      />
      {/* While the roles load, the current role stays selectable so a save keeps it. */}
      <SelectField
        name="anonymous_role"
        label={t("apps.anonymousRole")}
        description={t("apps.anonymousRoleHint")}
        defaultValue={current}
      >
        <option value="">{t("apps.noRole")}</option>
        {(roles.data?.map((role) => role.name) ?? (current ? [current] : [])).map((name) => (
          <option key={name} value={name}>
            {name}
          </option>
        ))}
      </SelectField>
    </Panel>
  );
}
