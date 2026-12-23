"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import type { ModelChoiceBody, ProviderResponse } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { formOptionalText, PairedModelFields } from "@/shared/ui";

import { useAddProviderModel, useProviders, useRemoveProviderModel } from "./provider-queries";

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
  const addModel = useAddProviderModel();
  const removeModel = useRemoveProviderModel();
  const current = value.provider ?? "";
  // A provider that lends no chat model has nothing to choose here.
  const offered = providers.data?.filter(
    (item) => !item.is_managed || item.configured || item.name === current,
  );
  const options =
    offered?.map((item) => ({
      value: item.name,
      label: item.configured ? item.label : t("model.notConfigured", { provider: item.label }),
    })) ?? (current ? [{ value: current, label: current }] : []);

  const chosen = providers.data?.find((item) => item.name === current);
  const suggestionsByProvider = Object.fromEntries(
    (providers.data ?? []).map((item) => [item.name, item.suggested_models ?? []]),
  );
  const placeholdersByProvider = Object.fromEntries(
    (providers.data ?? []).map((item) => [item.name, item.model_placeholder ?? undefined]),
  );
  const fixedModels = Object.fromEntries(
    (providers.data ?? [])
      .filter((item) => item.is_managed)
      .map((item) => [item.name, item.suggested_models ?? []]),
  );
  return (
    <div className="flex flex-col gap-1">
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
        modelSuggestionsByProvider={suggestionsByProvider}
        modelPlaceholdersByProvider={placeholdersByProvider}
        fixedModelsByProvider={fixedModels}
        onAddModel={(providerName, modelId) => {
          const target = providers.data?.find((item) => item.name === providerName);
          if (target?.configured) {
            addModel.mutate({ path: { provider: providerName }, body: { model: modelId } });
          }
        }}
        onRemoveModel={(providerName, modelId) => {
          const target = providers.data?.find((item) => item.name === providerName);
          if (target?.configured) {
            removeModel.mutate({ path: { provider: providerName, model: modelId } });
          }
        }}
        onCommit={onCommit}
      />
      {chosen && !chosen.configured ? (
        <p role="status" className="text-xs text-warning">
          {t("model.providerMissing", { provider: chosen.label })}{" "}
          <Link href={ROUTES.providers} className="font-medium text-primary hover:underline">
            {t("model.connectProvider")}
          </Link>
        </p>
      ) : null}
    </div>
  );
}

/** The model choice from a form that renders `ModelChoiceFields`. */
export function readModelChoice(form: FormData): ModelChoiceBody {
  return { provider: formOptionalText(form, "provider"), model: formOptionalText(form, "model") };
}

/**
 * The choice a new app starts with: the first configured provider and its suggested model, or
 * nothing when no provider is configured yet (spec UI-01, smart defaults).
 */
export function defaultModelChoice(
  providers: readonly ProviderResponse[] | undefined,
): ModelChoiceBody {
  const first = providers?.find((item) => item.configured);
  return first
    ? { provider: first.name, model: first.model_placeholder ?? null }
    : { provider: null, model: null };
}

/** `defaultModelChoice` of the workspace's providers. */
export function useDefaultModelChoice(): ModelChoiceBody {
  return defaultModelChoice(useProviders().data);
}
