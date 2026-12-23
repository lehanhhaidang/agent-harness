"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type FusionMode,
  type RetrievalMethod,
  type RetrievalTestResponse,
  type RetrievedChunkResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  formChecked,
  formOptionalText,
  formText,
  Panel,
  PanelSkeleton,
  SelectField,
  TextareaField,
} from "@/shared/ui";

import { ChunkHeading } from "./chunk-heading";
import { useKnowledgeBase, useRetrievalTest } from "./knowledge-queries";
import { ConditionsEditor } from "./properties/conditions-editor";
import { type ConditionDraft, toConditions } from "./properties/property-values";
import { KeywordsOnlyNote, RerankFields } from "./source-fields";

const DEFAULT_TEST_TOP_K = 4;
const METHODS: RetrievalMethod[] = ["hybrid", "vector", "full_text"];
const FUSION_MODES: FusionMode[] = ["rrf", "weighted"];

/** Ask the base a question as an end user would, choosing retrieval parameters on the spot. */
export function RetrievalTestPage({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const kb = useKnowledgeBase(kbId);
  const test = useRetrievalTest();
  const [method, setMethod] = useState<RetrievalMethod>("hybrid");
  const [fusionMode, setFusionMode] = useState<FusionMode>("rrf");
  const [rerank, setRerank] = useState<{
    rerank_enabled: boolean;
    rerank_provider: string | null;
    rerank_model: string | null;
  }>({ rerank_enabled: false, rerank_provider: null, rerank_model: null });

  const [conditions, setConditions] = useState<ConditionDraft[]>([]);

  const isExternal = Boolean(kb.data?.external);
  const propertyFields = kb.data?.property_fields ?? [];

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const threshold = formOptionalText(form, "score_threshold");
    const rawWeight = formOptionalText(form, "vector_weight");
    const rerankEnabled = !isExternal && formChecked(form, "rerank_enabled");
    test.mutate({
      path: { kb_id: kbId },
      body: {
        query: formText(form, "query").trim(),
        method,
        fusion_mode: fusionMode,
        vector_weight: rawWeight === null ? 0.7 : Number(rawWeight),
        top_k: Number(formText(form, "top_k")) || DEFAULT_TEST_TOP_K,
        score_threshold: threshold === null ? null : Number(threshold),
        rerank_enabled: rerankEnabled,
        rerank_provider: rerankEnabled
          ? (formOptionalText(form, "rerank_provider") ?? rerank.rerank_provider)
          : null,
        rerank_model: rerankEnabled
          ? (formOptionalText(form, "rerank_model") ?? rerank.rerank_model)
          : null,
        filters: toConditions(conditions, propertyFields),
      },
    });
  }

  return (
    <div className="flex flex-col gap-6">
      <Panel title={t("knowledge.test.title")} description={t("knowledge.test.hint")}>
        {kb.data && !isExternal && !kb.data.embedding?.provider ? <KeywordsOnlyNote /> : null}
        <form onSubmit={submit} className="@container flex flex-col gap-4">
          <TextareaField name="query" label={t("knowledge.test.query")} required maxLength={2000} />
          <div className="grid gap-4 @lg:grid-cols-2 @3xl:grid-cols-3">
            {!isExternal ? (
              <>
                <SelectField
                  name="method"
                  label={t("knowledge.method")}
                  value={method}
                  onValueChange={(next) => setMethod(next as RetrievalMethod)}
                  options={METHODS.map((item) => ({
                    value: item,
                    label: t(`knowledge.methods.${item}`),
                  }))}
                />
                {method === "hybrid" ? (
                  <>
                    <SelectField
                      name="fusion_mode"
                      label={t("knowledge.fusionMode")}
                      value={fusionMode}
                      onValueChange={(next) => setFusionMode(next as FusionMode)}
                      options={FUSION_MODES.map((item) => ({
                        value: item,
                        label: t(`knowledge.fusionModes.${item}`),
                      }))}
                    />
                    <Field label={t("knowledge.vectorWeight")}>
                      <FieldControl
                        name="vector_weight"
                        type="number"
                        required
                        min={0}
                        max={1}
                        step={0.05}
                        defaultValue={0.7}
                      />
                    </Field>
                  </>
                ) : null}
              </>
            ) : null}
            <Field label={t("knowledge.topK")}>
              <FieldControl
                name="top_k"
                type="number"
                required
                min={1}
                max={20}
                defaultValue={DEFAULT_TEST_TOP_K}
              />
            </Field>
            <Field
              label={t("knowledge.scoreThreshold")}
              description={t("knowledge.scoreThresholdHint")}
            >
              <FieldControl name="score_threshold" type="number" min={0} max={1} step={0.05} />
            </Field>
          </div>
          {!isExternal ? (
            <div className="border-t border-border pt-4">
              <RerankFields
                enabled={rerank.rerank_enabled}
                provider={rerank.rerank_provider}
                model={rerank.rerank_model}
                onCommit={(patch) => {
                  if (patch) setRerank(patch);
                }}
              />
            </div>
          ) : null}
          {propertyFields.length > 0 ? (
            <fieldset className="flex flex-col gap-3 border-t border-border pt-4">
              <legend className="sr-only">{t("knowledge.properties.conditions")}</legend>
              <p className="text-sm font-medium" aria-hidden="true">
                {t("knowledge.properties.conditions")}
              </p>
              <ConditionsEditor
                fields={propertyFields}
                drafts={conditions}
                onChange={setConditions}
              />
            </fieldset>
          ) : null}
          <FormError>{test.isError ? errorText(test.error) : null}</FormError>
          <div className="flex justify-end">
            <Button type="submit" className="min-w-24" disabled={test.isPending}>
              {test.isPending ? t("common.loading") : t("knowledge.test.run")}
            </Button>
          </div>
        </form>
      </Panel>
      {test.isPending ? <PanelSkeleton lines={4} label={t("common.loading")} /> : null}
      {!test.isPending && test.data ? <TestResult result={test.data} /> : null}
    </div>
  );
}

function TestResult({ result }: { result: RetrievalTestResponse }) {
  const { t } = useTranslation();
  return (
    <Panel
      title={t("knowledge.test.results", { count: result.chunks.length })}
      description={
        result.method
          ? t(`knowledge.methods.${result.method}`)
          : t("knowledge.searchModes.external")
      }
    >
      {result.warnings.map((warning) => (
        <p key={warning} className="text-sm text-danger">
          {t(`knowledge.test.warnings.${warning}`)}
        </p>
      ))}
      {result.chunks.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.test.nothing")}</p>
      ) : null}
      <ol className="flex flex-col gap-3">
        {result.chunks.map((chunk, index) => (
          <ResultChunk key={chunk.segment_id ?? `external-${index}`} chunk={chunk} />
        ))}
      </ol>
      {result.relations.length ? (
        <section className="flex flex-col gap-2 text-sm">
          <h3 className="font-medium">{t("knowledge.test.relations")}</h3>
          <ul className="flex flex-col gap-1">
            {result.relations.map((relation) => (
              <li key={`${relation.source}|${relation.target}|${relation.description}`}>
                <span className="font-medium">
                  {relation.source} – {relation.target}
                </span>
                <span className="text-muted">: {relation.description}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </Panel>
  );
}

function score(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toFixed(3);
}

function ResultChunk({ chunk }: { chunk: RetrievedChunkResponse }) {
  const { t } = useTranslation();
  return (
    <li className="flex flex-col gap-2 rounded-control border border-border p-3 text-sm">
      <p className="flex flex-wrap gap-x-3 text-xs text-muted tabular-nums">
        {chunk.from_graph ? (
          <span className="font-medium text-foreground">{t("knowledge.test.fromGraph")}</span>
        ) : (
          <>
            <span className="font-medium text-foreground">
              {t("knowledge.test.score", { score: score(chunk.score) })}
            </span>
            <span>{t("knowledge.test.vector", { score: score(chunk.vector_score) })}</span>
            <span>{t("knowledge.test.keyword", { score: score(chunk.keyword_score) })}</span>
          </>
        )}
        <span>
          {chunk.document_name || t("knowledge.test.untitled")}
          {chunk.page ? ` · ${t("knowledge.page", { page: chunk.page })}` : ""}
        </span>
      </p>
      <ChunkHeading heading={chunk.heading} />
      <p className="whitespace-pre-wrap">{chunk.content}</p>
      {chunk.children.length ? (
        <details>
          <summary className="cursor-pointer text-xs text-muted">
            {t("knowledge.test.matchedChildren", { count: chunk.children.length })}
          </summary>
          <ul className="mt-2 flex flex-col gap-2">
            {chunk.children.map((child) => (
              <li key={child.segment_id} className="rounded-control bg-background p-2 text-xs">
                <span className="text-muted">
                  {t("knowledge.test.score", { score: score(child.score) })}
                </span>
                {child.heading !== chunk.heading ? <ChunkHeading heading={child.heading} /> : null}
                <p className="whitespace-pre-wrap">{child.content}</p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </li>
  );
}
