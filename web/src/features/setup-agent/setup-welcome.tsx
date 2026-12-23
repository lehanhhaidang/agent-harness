"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  ConnectionResult,
  useCheckConnection,
  useProviders,
  useSaveCredentials,
} from "@/features/providers";
import { useApiErrorText } from "@/shared/api";
import { Button, Field, FieldControl, FormError, SelectField } from "@/shared/ui";

import { useUpdateSetupAgent } from "./setup-agent-queries";

/** Where each provider hands out API keys. */
const KEY_PAGES: Record<string, string> = {
  openai: "https://platform.openai.com/api-keys",
  openrouter: "https://openrouter.ai/keys",
  anthropic: "https://console.anthropic.com/settings/keys",
};

/**
 * The fixed welcome (spec P4-03, items 1-2): written here, not by a model, since none can answer yet. The key is
 * checked with the provider before it can be saved, and goes only to the Admin UI's own provider API.
 */
export function SetupWelcome() {
  const { t } = useTranslation();
  const providers = useProviders();
  const options = (providers.data ?? [])
    .filter((p) => !p.is_managed)
    .map((p) => ({ value: p.name, label: p.label }));
  const [provider, setProvider] = useState<string | null>(null);
  const chosen = provider ?? options[0]?.value ?? "";
  const suggestion = providers.data?.find((p) => p.name === chosen)?.model_placeholder ?? "";

  return (
    <div className="flex flex-col gap-4 text-sm">
      <div className="flex flex-col gap-2">
        <p className="font-medium">{t("setupAgent.welcome.greeting")}</p>
        <p className="text-muted">{t("setupAgent.welcome.intro")}</p>
      </div>
      {chosen ? (
        <KeyForm
          key={chosen}
          options={options}
          provider={chosen}
          onProvider={setProvider}
          suggestion={suggestion}
        />
      ) : null}
      <p className="text-xs text-muted">
        <Link href="/providers" className="underline underline-offset-2 hover:text-foreground">
          {t("setupAgent.welcome.myself")}
        </Link>
      </p>
    </div>
  );
}

type KeyFormProps = {
  options: { value: string; label: string }[];
  provider: string;
  onProvider: (provider: string) => void;
  suggestion: string;
};

function KeyForm({ options, provider, onProvider, suggestion }: KeyFormProps) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const check = useCheckConnection();
  const saveKey = useSaveCredentials();
  const update = useUpdateSetupAgent();
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(suggestion);
  const [checked, setChecked] = useState<string | null>(null);
  const typed = `${model}\n${apiKey}`;
  const passed = checked === typed && check.data?.ok === true;
  const saving = saveKey.isPending || update.isPending;

  function test() {
    setChecked(null);
    check.mutate(
      { path: { provider }, body: { model, values: { api_key: apiKey } } },
      { onSuccess: () => setChecked(typed) },
    );
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!passed) return;
    await saveKey.mutateAsync({ path: { provider }, body: { values: { api_key: apiKey } } });
    await update.mutateAsync({ body: { enabled: true, model: { provider, model } } });
  }

  const failure = saveKey.error ?? update.error;
  return (
    <form className="flex flex-col gap-3" onSubmit={(event) => void save(event)}>
      <SelectField
        label={t("setupAgent.welcome.provider")}
        options={options}
        value={provider}
        onValueChange={onProvider}
      />
      <Field label={t("setupAgent.welcome.apiKey")}>
        <FieldControl
          type="password"
          autoComplete="off"
          spellCheck={false}
          required
          value={apiKey}
          onChange={(event) => setApiKey(event.currentTarget.value)}
        />
      </Field>
      {KEY_PAGES[provider] ? (
        <a
          href={KEY_PAGES[provider]}
          target="_blank"
          rel="noreferrer"
          className="-mt-1 text-xs text-primary underline underline-offset-2"
        >
          {t("setupAgent.welcome.whereKey")}
        </a>
      ) : null}
      <Field label={t("setupAgent.welcome.model")} description={t("setupAgent.welcome.modelHint")}>
        <FieldControl
          required
          value={model}
          onChange={(event) => setModel(event.currentTarget.value)}
        />
      </Field>
      <p className="rounded-control bg-foreground/4 px-3 py-2 text-xs text-muted">
        {t("setupAgent.welcome.keyNote")}
      </p>
      <ConnectionResult check={check} />
      {failure ? <FormError>{errorText(failure)}</FormError> : null}
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="secondary"
          disabled={!apiKey || !model || check.isPending}
          onClick={test}
        >
          {t("setupAgent.welcome.check")}
        </Button>
        <Button type="submit" disabled={!passed || saving}>
          {t("setupAgent.welcome.save")}
        </Button>
      </div>
    </form>
  );
}
