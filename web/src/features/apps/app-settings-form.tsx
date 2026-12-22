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
  formText,
  PageHeader,
  Panel,
  type SaveIndicatorState,
  useSaveIndicator,
} from "@/shared/ui";

import { useUpdateApp } from "./app-queries";

type Section = "general" | "memory";

const MIN_MEMORY_TOKENS = 1_000;
const MAX_MEMORY_TOKENS = 500_000;

/** Which parts of the app's settings a page shows. Saving keeps the parts it does not show. */
export type AppSettingsPart = "name" | "model";

function currentSettings(app: AppResponse): AppSettingsBody {
  return {
    name: app.name,
    model: app.model,
    show_tool_activity: app.show_tool_activity,
    memory_tokens: app.memory_tokens,
    summarize_history: app.summarize_history,
  };
}

/**
 * The saved settings with the fields this form shows read from it. Checkboxes and selects commit through
 * `overrides`, so only text fields are read here.
 */
export function readSettings(form: FormData, app: AppResponse): AppSettingsBody {
  const base = currentSettings(app);
  return {
    ...base,
    name: form.has("name") ? formText(form, "name").trim() : base.name,
    model: form.has("provider") ? readModelChoice(form) : base.model,
    memory_tokens: form.has("memory_tokens")
      ? Number(formText(form, "memory_tokens"))
      : base.memory_tokens,
  };
}

function sameSettings(body: AppSettingsBody, app: AppResponse): boolean {
  const model = body.model ?? { provider: null, model: null };
  return (
    body.name === app.name &&
    (model.provider ?? null) === (app.model.provider ?? null) &&
    (model.model ?? null) === (app.model.model ?? null) &&
    (body.show_tool_activity ?? true) === app.show_tool_activity &&
    body.memory_tokens === app.memory_tokens &&
    body.summarize_history === app.summarize_history
  );
}

/** The app's name and model; auto-saved on blur or selection. Access settings live on its deployments. */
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
      {shows("model") ? (
        <Panel
          title={t("apps.memory")}
          saveState={stateFor("memory")}
          savingLabel={savingLabel}
          savedLabel={savedLabel}
        >
          <Field
            label={t("apps.memoryTokens")}
            description={t("apps.memoryTokensHint")}
            className="max-w-sm"
          >
            <FieldControl
              name="memory_tokens"
              type="number"
              inputMode="numeric"
              required
              min={MIN_MEMORY_TOKENS}
              max={MAX_MEMORY_TOKENS}
              defaultValue={app.memory_tokens}
              onBlur={() => saveSection("memory")}
            />
          </Field>
          <div className="flex flex-col gap-1">
            <CheckboxField
              label={t("apps.summarizeHistory")}
              checked={app.summarize_history}
              onCheckedChange={(checked) =>
                saveSection("memory", { summarize_history: checked === true })
              }
            />
            <p className="text-xs text-muted">{t("apps.summarizeHistoryHint")}</p>
          </div>
        </Panel>
      ) : null}
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </form>
  );
}
