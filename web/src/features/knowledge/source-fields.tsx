"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { EmbeddingBody, ReaderKind, ReaderStatusResponse } from "@/shared/api";
import { CheckboxField, FieldSkeleton, PairedModelFields, SelectField } from "@/shared/ui";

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
  onChange,
}: {
  reader?: ReaderKind;
  fallback?: boolean;
  onChange?: (next: { reader: ReaderKind; reader_fallback: boolean }) => void;
}) {
  const { t } = useTranslation();
  const statuses = useReaderStatuses();
  const [currentReader, setCurrentReader] = useState<ReaderKind>(reader);
  const [currentFallback, setCurrentFallback] = useState(fallback);
  const [prev, setPrev] = useState({ reader, fallback });

  if (prev.reader !== reader || prev.fallback !== fallback) {
    setPrev({ reader, fallback });
    setCurrentReader(reader);
    setCurrentFallback(fallback);
  }

  return (
    <div className="flex flex-col gap-3">
      {!statuses.data && !statuses.isError ? (
        <FieldSkeleton
          name="reader"
          defaultValue={currentReader}
          label={t("knowledge.reader")}
          description={t("knowledge.readerHint")}
        />
      ) : (
        <SelectField
          name="reader"
          label={t("knowledge.reader")}
          description={t("knowledge.readerHint")}
          value={currentReader}
          onValueChange={(next) => {
            const kind = next as ReaderKind;
            setCurrentReader(kind);
            onChange?.({ reader: kind, reader_fallback: currentFallback });
          }}
          options={(
            statuses.data ?? [{ kind: currentReader, configured: true, reachable: true }]
          ).map((status) => {
            const problem = readerProblem(status);
            const label = t(`knowledge.readers.${status.kind}`);
            return {
              value: status.kind,
              label: problem ? `${label} — ${t(problem)}` : label,
              disabled: !status.configured,
            };
          })}
        />
      )}
      <CheckboxField
        name="reader_fallback"
        label={t("knowledge.readerFallback")}
        checked={currentFallback}
        onCheckedChange={(checked) => {
          setCurrentFallback(checked);
          onChange?.({ reader: currentReader, reader_fallback: checked });
        }}
      />
    </div>
  );
}

/** Embedding provider and model. Both empty: the base is searched by keywords only. */
export function EmbeddingFields({
  provider,
  model,
  onCommit,
}: {
  provider?: string | null;
  model?: string | null;
  onCommit?: (embedding: Required<EmbeddingBody>) => void;
}) {
  const { t } = useTranslation();
  const providers = useEmbeddingProviders();
  const current = provider ?? "";
  const list =
    providers.data ?? (current ? [{ name: current, label: current, configured: true }] : []);

  return (
    <PairedModelFields
      provider={provider}
      model={model}
      loading={!providers.data && !providers.isError}
      emptyLabel={t("knowledge.noEmbedding")}
      options={list.map((option) => ({
        value: option.name,
        label: option.configured
          ? option.label
          : t("model.notConfigured", { provider: option.label }),
      }))}
      providerLabel={t("knowledge.embeddingProvider")}
      providerDescription={t("knowledge.embeddingHint")}
      modelLabel={t("knowledge.embeddingModel")}
      modelDescription={t("knowledge.embeddingModelHint")}
      modelPlaceholder="text-embedding-3-small"
      onCommit={onCommit}
    />
  );
}
