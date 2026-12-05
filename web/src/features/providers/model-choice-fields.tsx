"use client";

import { useTranslation } from "react-i18next";

import type { ModelChoiceBody } from "@/shared/api";
import { formOptionalText, PairedModelFields } from "@/shared/ui";

import { useProviders } from "./provider-queries";

/**
 * Provider and model inputs for a model choice. Leaving both empty means
 * "not set": an app then has no model, and a role uses its app's model.
 */
export function ModelChoiceFields({
  value,
  emptyLabel,
  onCommit,
}: {
  value: ModelChoiceBody;
  /** Text of the empty provider option, e.g. "Use the app's model". */
  emptyLabel: string;
  onCommit?: (choice: ModelChoiceBody) => void;
}) {
  const { t } = useTranslation();
  const providers = useProviders();
  const current = value.provider ?? "";
  const options =
    providers.data?.map((item) => ({
      value: item.name,
      label: item.configured ? item.label : t("model.notConfigured", { provider: item.label }),
    })) ?? (current ? [{ value: current, label: current }] : []);

  return (
    <PairedModelFields
      provider={value.provider}
      model={value.model}
      loading={!providers.data && !providers.isError}
      emptyLabel={emptyLabel}
      options={options}
      providerLabel={t("model.provider")}
      providerDescription={t("model.providerHint")}
      modelLabel={t("model.model")}
      modelDescription={t("model.modelHint")}
      onCommit={onCommit}
    />
  );
}

/** The model choice from a form that renders `ModelChoiceFields`. */
export function readModelChoice(form: FormData): ModelChoiceBody {
  return { provider: formOptionalText(form, "provider"), model: formOptionalText(form, "model") };
}
