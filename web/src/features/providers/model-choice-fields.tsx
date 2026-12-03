"use client";

import { useTranslation } from "react-i18next";

import type { ModelChoiceBody } from "@/shared/api";
import { Field, FieldControl, formOptionalText, SelectField } from "@/shared/ui";

import { useProviders } from "./provider-queries";

/**
 * Provider and model inputs for a model choice. Leaving both empty means
 * "not set": an app then has no model, and a role uses its app's model.
 */
export function ModelChoiceFields({
  value,
  emptyLabel,
}: {
  value: ModelChoiceBody;
  /** Text of the empty provider option, e.g. "Use the app's model". */
  emptyLabel: string;
}) {
  const { t } = useTranslation();
  const providers = useProviders();
  const current = value.provider ?? "";
  // One keyed list, so the current option keeps its DOM node (and the selection) when the list arrives.
  const options =
    providers.data?.map((provider) => ({
      value: provider.name,
      label: provider.configured
        ? provider.label
        : t("model.notConfigured", { provider: provider.label }),
    })) ?? (current ? [{ value: current, label: current }] : []);

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {/* While the list loads, the current choice stays selectable so a save keeps it. */}
      <SelectField
        name="provider"
        label={t("model.provider")}
        description={t("model.providerHint")}
        defaultValue={current}
      >
        <option value="">{emptyLabel}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </SelectField>
      <Field label={t("model.model")} description={t("model.modelHint")}>
        <FieldControl name="model" defaultValue={value.model ?? ""} maxLength={200} />
      </Field>
    </div>
  );
}

/** The model choice from a form that renders `ModelChoiceFields`. */
export function readModelChoice(form: FormData): ModelChoiceBody {
  return { provider: formOptionalText(form, "provider"), model: formOptionalText(form, "model") };
}
