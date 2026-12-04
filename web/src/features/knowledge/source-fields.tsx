"use client";

import { useTranslation } from "react-i18next";

import type { ReaderKind, ReaderStatusResponse } from "@/shared/api";
import { CheckboxField, Field, FieldControl, SelectField } from "@/shared/ui";

import { useEmbeddingProviders, useReaderStatuses } from "./knowledge-queries";

function readerProblem(
  status: ReaderStatusResponse,
): "knowledge.readerMissing" | "knowledge.readerDown" | null {
  if (!status.configured) return "knowledge.readerMissing";
  return status.reachable ? null : "knowledge.readerDown";
}

/** Which reader extracts text, with whether each optional reader is installed and answering. */
export function ReaderFields({
  reader = "builtin",
  fallback = false,
}: {
  reader?: ReaderKind;
  fallback?: boolean;
}) {
  const { t } = useTranslation();
  const statuses = useReaderStatuses();
  return (
    <div className="flex flex-col gap-3">
      <SelectField
        name="reader"
        label={t("knowledge.reader")}
        description={t("knowledge.readerHint")}
        defaultValue={reader}
      >
        {(statuses.data ?? [{ kind: reader, configured: true, reachable: true }]).map((status) => {
          const problem = readerProblem(status);
          return (
            <option key={status.kind} value={status.kind} disabled={!status.configured}>
              {t(`knowledge.readers.${status.kind}`)}
              {problem ? ` — ${t(problem)}` : ""}
            </option>
          );
        })}
      </SelectField>
      <CheckboxField
        name="reader_fallback"
        label={t("knowledge.readerFallback")}
        defaultChecked={fallback}
      />
    </div>
  );
}

/** Embedding provider and model. Both empty: the base is searched by keywords only. */
export function EmbeddingFields({
  provider,
  model,
}: {
  provider?: string | null;
  model?: string | null;
}) {
  const { t } = useTranslation();
  const providers = useEmbeddingProviders();
  const current = provider ?? "";
  const options =
    providers.data ?? (current ? [{ name: current, label: current, configured: true }] : []);
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <SelectField
        name="provider"
        label={t("knowledge.embeddingProvider")}
        description={t("knowledge.embeddingHint")}
        defaultValue={current}
      >
        <option value="">{t("knowledge.noEmbedding")}</option>
        {options.map((option) => (
          <option key={option.name} value={option.name}>
            {option.configured
              ? option.label
              : t("model.notConfigured", { provider: option.label })}
          </option>
        ))}
      </SelectField>
      <Field label={t("knowledge.embeddingModel")} description={t("knowledge.embeddingModelHint")}>
        <FieldControl
          name="model"
          maxLength={200}
          defaultValue={model ?? ""}
          placeholder="text-embedding-3-small"
        />
      </Field>
    </div>
  );
}
