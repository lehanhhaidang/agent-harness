"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { EmbeddingBody, ReaderKind, ReaderStatusResponse } from "@/shared/api";
import {
  CheckboxField,
  Field,
  FieldControl,
  PairedModelFields,
  SelectField,
  modelForProvider,
  modelOptions,
} from "@/shared/ui";

import { useEmbeddingProviders, useReaderStatuses, useRerankProviders } from "./knowledge-queries";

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

/** What a base without an embedding model cannot do. */
export function KeywordsOnlyNote() {
  const { t } = useTranslation();
  return <p className="text-sm text-warning">{t("knowledge.keywordsOnlyNote")}</p>;
}

/** Embedding provider and model. Both empty: the base is searched by keywords only. */
export function EmbeddingFields({
  provider,
  model,
  emptyLabel,
  onCommit,
  onChange,
}: {
  provider?: string | null;
  model?: string | null;
  /** What leaving it empty means here; by default the base is searched by keywords only. */
  emptyLabel?: string;
  onCommit?: (embedding: Required<EmbeddingBody>) => void;
  onChange?: (embedding: Required<EmbeddingBody>) => void;
}) {
  const { t } = useTranslation();
  const providers = useEmbeddingProviders();
  const current = provider ?? "";
  const [prevProvider, setPrevProvider] = useState(current);
  const [chosen, setChosen] = useState(current);
  if (prevProvider !== current) {
    setPrevProvider(current);
    setChosen(current);
  }
  const loading = !providers.data && !providers.isError;
  const list =
    providers.data ?? (current ? [{ name: current, label: current, configured: true }] : []);

  return (
    <>
      <PairedModelFields
        provider={provider}
        model={model}
        loading={loading}
        emptyLabel={emptyLabel ?? t("knowledge.noEmbedding")}
        options={list.map((option) => ({
          value: option.name,
          label: option.configured
            ? option.label
            : t("model.notConfigured", { provider: option.label }),
        }))}
        providerLabel={t("knowledge.embeddingProvider")}
        providerDescription={emptyLabel ? undefined : t("knowledge.embeddingHint")}
        modelLabel={t("knowledge.embeddingModel")}
        modelDescription={t("knowledge.embeddingModelHint")}
        modelPlaceholder="text-embedding-3-small"
        fixedModelsByProvider={Object.fromEntries(
          (providers.data ?? [])
            .filter((item) => item.models?.length)
            .map((item) => [item.name, item.models ?? []]),
        )}
        modelSuggestionsByProvider={Object.fromEntries(
          (providers.data ?? []).map((item) => [item.name, item.suggested_models ?? []]),
        )}
        onCommit={onCommit}
        onChange={(next) => {
          setChosen(next.provider ?? "");
          onChange?.(next);
        }}
      />
      {chosen || loading || emptyLabel ? null : <KeywordsOnlyNote />}
    </>
  );
}

/** Optional cross-encoder rerank toggle and provider/model selector. */
export function RerankFields({
  enabled = false,
  provider,
  model,
  onCommit,
}: {
  enabled?: boolean;
  provider?: string | null;
  model?: string | null;
  onCommit?: (patch?: {
    rerank_enabled: boolean;
    rerank_provider: string | null;
    rerank_model: string | null;
  }) => void;
}) {
  const { t } = useTranslation();
  const providers = useRerankProviders();
  const [isEnabled, setIsEnabled] = useState(enabled);
  const [selectedProvider, setSelectedProvider] = useState(provider ?? "");
  const [selectedModel, setSelectedModel] = useState(model ?? "");
  const [prev, setPrev] = useState({ enabled, provider, model });

  if (prev.enabled !== enabled || prev.provider !== provider || prev.model !== model) {
    setPrev({ enabled, provider, model });
    setIsEnabled(enabled);
    setSelectedProvider(provider ?? "");
    setSelectedModel(model ?? "");
  }

  const list = providers.data ?? [];
  const activeOption = list.find((item) => item.name === selectedProvider);
  const placeholder = activeOption?.model_placeholder ?? "cohere/rerank-v3.5";

  function commitNext(nextEnabled: boolean, nextProvider: string, nextModel: string) {
    const cleanProvider = nextProvider.trim() || null;
    const cleanModel = nextModel.trim() || null;
    if (nextEnabled && (!cleanProvider || !cleanModel)) return;
    onCommit?.({
      rerank_enabled: nextEnabled,
      rerank_provider: cleanProvider,
      rerank_model: cleanModel,
    });
  }

  return (
    <div className="flex flex-col gap-3">
      <CheckboxField
        name="rerank_enabled"
        label={t("knowledge.rerank")}
        checked={isEnabled}
        onCheckedChange={(checked) => {
          const defaultProvider = selectedProvider || list.find((p) => p.configured)?.name || "";
          const defaultModel =
            selectedModel || list.find((p) => p.name === defaultProvider)?.model_placeholder || "";
          setIsEnabled(checked);
          if (checked && !selectedProvider && defaultProvider) setSelectedProvider(defaultProvider);
          if (checked && !selectedModel && defaultModel) setSelectedModel(defaultModel);
          commitNext(
            checked,
            checked ? defaultProvider : selectedProvider,
            checked ? defaultModel : selectedModel,
          );
        }}
      />
      {isEnabled ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            name="rerank_provider"
            label={t("knowledge.rerankProvider")}
            value={selectedProvider}
            onValueChange={(next) => {
              const nextModel = modelForProvider(list, {
                from: selectedProvider,
                to: next,
                model: selectedModel,
              });
              setSelectedProvider(next);
              setSelectedModel(nextModel);
              commitNext(true, next, nextModel);
            }}
            options={list.map((item) => ({
              value: item.name,
              label: item.configured
                ? item.label
                : t("model.notConfigured", { provider: item.label }),
            }))}
          />
          {activeOption?.models?.length ? (
            <SelectField
              name="rerank_model"
              label={t("knowledge.rerankModel")}
              description={t("knowledge.rerankHint")}
              value={selectedModel}
              onValueChange={(next) => {
                setSelectedModel(next);
                commitNext(true, selectedProvider, next);
              }}
              options={modelOptions(activeOption.models, selectedModel)}
            />
          ) : (
            <Field label={t("knowledge.rerankModel")} description={t("knowledge.rerankHint")}>
              <FieldControl
                name="rerank_model"
                value={selectedModel}
                placeholder={placeholder}
                onChange={(event) => setSelectedModel(event.target.value)}
                onBlur={() => commitNext(true, selectedProvider, selectedModel)}
              />
            </Field>
          )}
        </div>
      ) : (
        <>
          <input type="hidden" name="rerank_provider" value={selectedProvider} />
          <input type="hidden" name="rerank_model" value={selectedModel} />
        </>
      )}
    </div>
  );
}
