"use client";

import { useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields, readModelChoice } from "@/features/providers";
import { type AppResponse, type AppSettingsBody, useApiErrorText } from "@/shared/api";
import {
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  formLines,
  formOptionalText,
  formText,
  PageHeader,
  Panel,
  type SaveIndicatorState,
  useSaveIndicator,
} from "@/shared/ui";

import { useUpdateApp } from "./app-queries";

type Section = "general" | "jwt" | "anonymous";

/** Which parts of the app's settings a page shows. Saving keeps the parts it does not show. */
export type AppSettingsPart = "name" | "model";

function currentSettings(app: AppResponse): AppSettingsBody {
  return {
    name: app.name,
    allowed_origins: app.allowed_origins,
    model: app.model,
    anonymous_enabled: app.anonymous_enabled,
    anonymous_role: app.anonymous_role ?? null,
    jwt_issuer: app.jwt_issuer ?? null,
    jwt_audience: app.jwt_audience ?? null,
    jwks_url: app.jwks_url ?? null,
    roles_claim: app.roles_claim,
    history_enabled: app.history_enabled,
    show_tool_activity: app.show_tool_activity,
  };
}

/**
 * The saved settings with the fields this form shows read from it. Checkboxes and selects commit through
 * `overrides`, so only text fields are read here.
 */
export function readSettings(form: FormData, app: AppResponse): AppSettingsBody {
  const base = currentSettings(app);
  const has = (name: string) => form.has(name);
  return {
    ...base,
    name: has("name") ? formText(form, "name").trim() : base.name,
    allowed_origins: has("allowed_origins")
      ? formLines(form, "allowed_origins")
      : base.allowed_origins,
    model: has("provider") ? readModelChoice(form) : base.model,
    jwt_issuer: has("jwt_issuer") ? formOptionalText(form, "jwt_issuer") : base.jwt_issuer,
    jwt_audience: has("jwt_audience") ? formOptionalText(form, "jwt_audience") : base.jwt_audience,
    jwks_url: has("jwks_url") ? formOptionalText(form, "jwks_url") : base.jwks_url,
    roles_claim: has("roles_claim") ? formText(form, "roles_claim").trim() : base.roles_claim,
  };
}

function sameSettings(body: AppSettingsBody, app: AppResponse): boolean {
  const origins = body.allowed_origins ?? [];
  const model = body.model ?? { provider: null, model: null };
  const sameOrigins =
    origins.length === app.allowed_origins.length &&
    origins.every((origin, idx) => origin === app.allowed_origins[idx]);
  return (
    body.name === app.name &&
    sameOrigins &&
    (model.provider ?? null) === (app.model.provider ?? null) &&
    (model.model ?? null) === (app.model.model ?? null) &&
    body.anonymous_enabled === app.anonymous_enabled &&
    (body.anonymous_role ?? null) === (app.anonymous_role ?? null) &&
    (body.jwt_issuer ?? null) === (app.jwt_issuer ?? null) &&
    (body.jwt_audience ?? null) === (app.jwt_audience ?? null) &&
    (body.jwks_url ?? null) === (app.jwks_url ?? null) &&
    body.roles_claim === app.roles_claim &&
    (body.history_enabled ?? true) === app.history_enabled &&
    (body.show_tool_activity ?? true) === app.show_tool_activity
  );
}

/** The app's name and default model; auto-saved on blur or selection. Widget settings live on its deployments. */
export function AppSettingsForm({
  app,
  parts = ["name", "model"],
}: {
  app: AppResponse;
  parts?: readonly AppSettingsPart[];
}) {
  const shows = (part: AppSettingsPart) => parts.includes(part);
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateApp();
  const indicator = useSaveIndicator();
  const [activeSection, setActiveSection] = useState<Section>("general");
  const formRef = useRef<HTMLFormElement>(null);

  function saveSection(section: Section, overrides?: Partial<AppSettingsBody>) {
    const formEl = formRef.current;
    if (!formEl) return;
    if (!formEl.checkValidity()) {
      formEl.reportValidity();
      return;
    }
    const body = { ...readSettings(new FormData(formEl), app), ...overrides };
    const model = body.model ?? { provider: null, model: null };
    // Guard incomplete paired states so the admin can finish choosing the companion field first.
    if (((model.provider ?? null) === null) !== ((model.model ?? null) === null)) return;
    if (body.anonymous_enabled && !body.anonymous_role) return;
    if (sameSettings(body, app)) return;

    setActiveSection(section);
    indicator.markSaving();
    update.mutate(
      { path: { app_id: app.id }, body },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
  }

  const stateFor = (section: Section): SaveIndicatorState =>
    activeSection === section ? indicator.status : "idle";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    saveSection(activeSection);
  }

  const savingLabel = t("common.saving");
  const savedLabel = t("common.saved");

  const modelOnly = shows("model") && !shows("name");
  const nameOnly = shows("name") && !shows("model");

  return (
    <form ref={formRef} onSubmit={submit} className="flex flex-col gap-6">
      {modelOnly ? <PageHeader title={t("appNav.model")} /> : null}
      {nameOnly ? <PageHeader title={t("appNav.settings")} /> : null}
      <Panel
        title={modelOnly ? undefined : t("apps.general")}
        saveState={stateFor("general")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
      >
        {shows("name") ? (
          <Field label={t("fields.name")} className="max-w-sm">
            <FieldControl
              name="name"
              required
              maxLength={255}
              defaultValue={app.name}
              onBlur={() => saveSection("general")}
            />
          </Field>
        ) : null}
        {shows("name") ? (
          <div className="flex flex-col gap-1">
            <CheckboxField
              label={t("apps.showToolActivity")}
              checked={app.show_tool_activity}
              onCheckedChange={(checked) =>
                saveSection("general", { show_tool_activity: checked === true })
              }
            />
            <p className="text-xs text-muted">{t("apps.showToolActivityHint")}</p>
          </div>
        ) : null}
        {shows("model") ? (
          <div className="max-w-xl">
            <ModelChoiceFields
              value={app.model}
              emptyLabel={t("model.none")}
              onCommit={(choice) => saveSection("general", { model: choice })}
            />
          </div>
        ) : null}
      </Panel>
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </form>
  );
}
