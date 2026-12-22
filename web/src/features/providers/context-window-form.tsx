"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import {
  Button,
  ComboboxInput,
  Field,
  FieldControl,
  FormError,
  formText,
  useToast,
} from "@/shared/ui";

import { useContextWindow, useSaveContextWindow } from "./provider-queries";

const MIN_TOKENS = 1_000;
const MAX_TOKENS = 20_000_000;

/** Shows the detected context window of one of a provider's models and lets an admin enter another number. */
export function ContextWindowForm({
  provider,
  models,
}: {
  provider: string;
  models: readonly string[];
}) {
  const { t, i18n } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveContextWindow();
  const [typed, setTyped] = useState(models[0] ?? "");
  const [model, setModel] = useState(typed);
  const view = useContextWindow(provider, model);
  const number = (tokens: number) => tokens.toLocaleString(i18n.language);

  function explanation() {
    if (!view.data) return null;
    const { detected, entered, used } = view.data;
    if (detected) return t("providers.contextWindow.detected", { tokens: number(detected) });
    return entered ? null : t("providers.contextWindow.assumed", { tokens: number(used) });
  }

  function choose(value: string) {
    setTyped(value);
    setModel(value.trim());
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const tokens = formText(new FormData(event.currentTarget), "tokens").trim();
    save.mutate(
      { path: { provider }, body: { model, tokens: tokens ? Number(tokens) : null } },
      { onSuccess: () => toast.add({ title: t("providers.contextWindow.saved") }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex max-w-xl flex-col gap-4 border-t border-border pt-4">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-medium">{t("providers.contextWindow.title")}</h3>
        <p className="text-xs text-muted">{t("providers.contextWindow.description")}</p>
      </div>
      <div className="grid items-start gap-4 sm:grid-cols-2">
        <Field label={t("model.model")}>
          <ComboboxInput
            value={typed}
            options={models}
            maxLength={200}
            onValueChange={setTyped}
            onSelectOption={choose}
            onCommit={choose}
            onBlur={(event) => choose(event.target.value)}
          />
        </Field>
        <Field
          label={t("providers.contextWindow.tokens")}
          description={t("providers.contextWindow.tokensHint")}
        >
          <FieldControl
            key={`${model}:${view.data?.entered ?? ""}`}
            name="tokens"
            type="number"
            inputMode="numeric"
            min={MIN_TOKENS}
            max={MAX_TOKENS}
            defaultValue={view.data?.entered ?? ""}
            placeholder={view.data ? String(view.data.detected ?? view.data.used) : undefined}
          />
        </Field>
      </div>
      {/* The line keeps its height while loading, so nothing below it moves. */}
      <p role="status" className="min-h-4 text-xs text-muted">
        {explanation()}
      </p>
      <FormError>{view.isError ? errorText(view.error) : null}</FormError>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      <div className="flex justify-end">
        <Button
          type="submit"
          variant="secondary"
          disabled={save.isPending || !view.data || typed.trim() !== model}
        >
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
