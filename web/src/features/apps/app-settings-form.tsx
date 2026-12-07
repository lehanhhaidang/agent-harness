"use client";

import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields, readModelChoice } from "@/features/providers";
import { useRoles } from "@/features/roles";
import {
  type AppResponse,
  type AppSettingsBody,
  type ModelChoiceBody,
  useApiErrorText,
} from "@/shared/api";
import {
  CheckboxField,
  Field,
  FieldControl,
  FieldSkeleton,
  FormError,
  formChecked,
  formLines,
  formOptionalText,
  formText,
  Panel,
  type SaveIndicatorState,
  SelectField,
  TextareaField,
  useSaveIndicator,
} from "@/shared/ui";

import { useUpdateApp } from "./app-queries";

type Section = "general" | "jwt" | "anonymous";

function readSettings(form: FormData, modelOverride?: ModelChoiceBody): AppSettingsBody {
  return {
    name: formText(form, "name").trim(),
    allowed_origins: formLines(form, "allowed_origins"),
    model: modelOverride ?? readModelChoice(form),
    anonymous_enabled: formChecked(form, "anonymous_enabled"),
    anonymous_role: formOptionalText(form, "anonymous_role"),
    jwt_issuer: formOptionalText(form, "jwt_issuer"),
    jwt_audience: formOptionalText(form, "jwt_audience"),
    jwks_url: formOptionalText(form, "jwks_url"),
    roles_claim: formText(form, "roles_claim").trim(),
    history_enabled: formChecked(form, "history_enabled"),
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
    (body.history_enabled ?? true) === app.history_enabled
  );
}

/** Name, origins, default model, and visitor admission; auto-saved per panel on blur or selection. */
export function AppSettingsForm({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateApp();
  const indicator = useSaveIndicator();
  const [activeSection, setActiveSection] = useState<Section>("general");
  const [historyEnabled, setHistoryEnabled] = useState(app.history_enabled);
  const [prevHistory, setPrevHistory] = useState(app.history_enabled);
  const formRef = useRef<HTMLFormElement>(null);

  if (prevHistory !== app.history_enabled) {
    setPrevHistory(app.history_enabled);
    setHistoryEnabled(app.history_enabled);
  }

  function saveSection(section: Section, overrides?: Partial<AppSettingsBody>) {
    const formEl = formRef.current;
    if (!formEl) return;
    if (!formEl.checkValidity()) {
      formEl.reportValidity();
      return;
    }
    const body = { ...readSettings(new FormData(formEl)), ...overrides };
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

  return (
    <form ref={formRef} onSubmit={submit} className="flex flex-col gap-6">
      <Panel
        title={t("apps.general")}
        saveState={stateFor("general")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
      >
        <Field label={t("fields.name")}>
          <FieldControl
            name="name"
            required
            maxLength={255}
            defaultValue={app.name}
            onBlur={() => saveSection("general")}
          />
        </Field>
        <TextareaField
          name="allowed_origins"
          label={t("apps.allowedOrigins")}
          description={t("apps.allowedOriginsHint")}
          defaultValue={app.allowed_origins.join("\n")}
          placeholder="https://example.com"
          onBlur={() => saveSection("general")}
        />
        <ModelChoiceFields
          value={app.model}
          emptyLabel={t("model.none")}
          onCommit={(choice) => saveSection("general", { model: choice })}
        />
        <CheckboxField
          name="history_enabled"
          label={t("apps.historyEnabled")}
          checked={historyEnabled}
          onCheckedChange={(checked) => {
            setHistoryEnabled(checked);
            saveSection("general", { history_enabled: checked });
          }}
        />
      </Panel>
      <HostSignIn
        app={app}
        saveState={stateFor("jwt")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
        onBlurField={() => saveSection("jwt")}
      />
      <AnonymousAccess
        app={app}
        saveState={stateFor("anonymous")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
        onCommit={(patch) => saveSection("anonymous", patch)}
      />
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </form>
  );
}

/** Settings for users who arrive signed in on the host site. */
function HostSignIn({
  app,
  saveState,
  savingLabel,
  savedLabel,
  onBlurField,
}: {
  app: AppResponse;
  saveState: SaveIndicatorState;
  savingLabel: ReactNode;
  savedLabel: ReactNode;
  onBlurField: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Panel
      title={t("apps.hostSignIn")}
      description={t("apps.hostSignInHint")}
      saveState={saveState}
      savingLabel={savingLabel}
      savedLabel={savedLabel}
    >
      <Field label={t("apps.jwksUrl")}>
        <FieldControl
          name="jwks_url"
          type="url"
          defaultValue={app.jwks_url ?? ""}
          onBlur={onBlurField}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("apps.jwtIssuer")}>
          <FieldControl
            name="jwt_issuer"
            defaultValue={app.jwt_issuer ?? ""}
            onBlur={onBlurField}
          />
        </Field>
        <Field label={t("apps.jwtAudience")}>
          <FieldControl
            name="jwt_audience"
            defaultValue={app.jwt_audience ?? ""}
            onBlur={onBlurField}
          />
        </Field>
      </div>
      <Field label={t("apps.rolesClaim")} description={t("apps.rolesClaimHint")}>
        <FieldControl
          name="roles_claim"
          required
          maxLength={255}
          defaultValue={app.roles_claim}
          onBlur={onBlurField}
        />
      </Field>
    </Panel>
  );
}

function AnonymousAccess({
  app,
  saveState,
  savingLabel,
  savedLabel,
  onCommit,
}: {
  app: AppResponse;
  saveState: SaveIndicatorState;
  savingLabel: ReactNode;
  savedLabel: ReactNode;
  onCommit: (patch: Pick<AppSettingsBody, "anonymous_enabled" | "anonymous_role">) => void;
}) {
  const { t } = useTranslation();
  const roles = useRoles(app.id);
  const [enabled, setEnabled] = useState(app.anonymous_enabled);
  const [role, setRole] = useState(app.anonymous_role ?? "");
  const [prevApp, setPrevApp] = useState(app);

  if (
    prevApp.anonymous_enabled !== app.anonymous_enabled ||
    prevApp.anonymous_role !== app.anonymous_role
  ) {
    setPrevApp(app);
    setEnabled(app.anonymous_enabled);
    setRole(app.anonymous_role ?? "");
  }

  const roleNames = roles.data?.map((item) => item.name) ?? (role ? [role] : []);

  return (
    <Panel
      title={t("apps.anonymous")}
      description={t("apps.anonymousHint")}
      saveState={saveState}
      savingLabel={savingLabel}
      savedLabel={savedLabel}
    >
      <CheckboxField
        name="anonymous_enabled"
        label={t("apps.anonymousEnabled")}
        checked={enabled}
        onCheckedChange={(checked) => {
          setEnabled(checked);
          onCommit({ anonymous_enabled: checked, anonymous_role: role || null });
        }}
      />
      {/* While the roles load, a hidden input keeps the current role so a save preserves it. */}
      {!roles.data && !roles.isError ? (
        <FieldSkeleton
          name="anonymous_role"
          defaultValue={role}
          label={t("apps.anonymousRole")}
          description={t("apps.anonymousRoleHint")}
        />
      ) : (
        <SelectField
          name="anonymous_role"
          label={t("apps.anonymousRole")}
          description={t("apps.anonymousRoleHint")}
          value={role}
          onValueChange={(next) => {
            setRole(next);
            onCommit({ anonymous_enabled: enabled, anonymous_role: next || null });
          }}
          options={[
            { value: "", label: t("apps.noRole") },
            ...roleNames.map((name) => ({ value: name, label: name })),
          ]}
        />
      )}
    </Panel>
  );
}
