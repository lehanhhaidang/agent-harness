"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useProviders } from "@/features/providers";
import type { ProviderResponse, SetupAgentResponse } from "@/shared/api";
import { useApiErrorText } from "@/shared/api";
import { Button, Field, FieldControl, FormError, Panel, SelectField, Switch } from "@/shared/ui";

import { useSetupAgent, useUpdateSetupAgent } from "./setup-agent-queries";

/** The Setup Agent's only settings (spec P4-03, item 4): on or off, and its model among providers with a key. */
export function SetupAgentSettings() {
  const { t } = useTranslation();
  const settings = useSetupAgent();
  const providers = useProviders();
  if (!settings.data || !providers.data) return null;
  const configured = providers.data.filter((p) => p.configured);
  return (
    <Panel
      title={t("setupAgent.settings.title")}
      description={t("setupAgent.settings.description")}
    >
      <SettingsForm
        key={`${settings.data.provider}/${settings.data.model}/${settings.data.enabled}`}
        current={settings.data}
        providers={configured}
      />
    </Panel>
  );
}

function SettingsForm({
  current,
  providers,
}: {
  current: SetupAgentResponse;
  providers: ProviderResponse[];
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateSetupAgent();
  const [enabled, setEnabled] = useState(current.enabled);
  const [provider, setProvider] = useState(current.provider ?? providers[0]?.name ?? "");
  const [model, setModel] = useState(current.model ?? "");

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const chosen = provider && model ? { provider, model } : null;
    update.mutate({ body: { enabled, model: chosen } });
  }

  return (
    <form className="flex flex-col gap-4" onSubmit={save}>
      <label className="flex items-center gap-3 text-sm">
        <Switch checked={enabled} onCheckedChange={setEnabled} />
        {t("setupAgent.settings.enabled")}
      </label>
      {providers.length ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            label={t("setupAgent.welcome.provider")}
            options={providers.map((p) => ({ value: p.name, label: p.label }))}
            value={provider}
            onValueChange={setProvider}
          />
          <Field
            label={t("setupAgent.welcome.model")}
            description={t("setupAgent.settings.modelHint")}
          >
            <FieldControl value={model} onChange={(event) => setModel(event.currentTarget.value)} />
          </Field>
        </div>
      ) : (
        <p className="text-sm text-muted">{t("setupAgent.settings.noKey")}</p>
      )}
      {update.isError ? <FormError>{errorText(update.error)}</FormError> : null}
      <div>
        <Button type="submit" disabled={update.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
