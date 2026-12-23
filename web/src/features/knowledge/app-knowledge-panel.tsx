"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type AppKnowledgeBody,
  type AppKnowledgeFilterBody,
  type FusionMode,
  type PropertyConditionBody,
  type RetrievalMethod,
  type RetrievalMode,
  useApiErrorText,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  CheckboxField,
  cx,
  Field,
  FieldControl,
  FormError,
  formChecked,
  formOptionalText,
  formText,
  PageHeader,
  Panel,
  SelectField,
  SkeletonLines,
  useSaveIndicator,
} from "@/shared/ui";

import { CreateKnowledgeBaseDialog } from "./create-knowledge-base-dialog";
import { CHECKBOX_DEBOUNCE_MS } from "./knowledge-constants";
import { useAppKnowledge, useKnowledgeBases, useSetAppKnowledge } from "./knowledge-queries";
import { ConditionsDialog } from "./properties/conditions-dialog";
import { sameFilters } from "./properties/property-values";
import { RerankFields } from "./source-fields";

const METHODS: RetrievalMethod[] = ["hybrid", "vector", "full_text"];
const FUSION_MODES: FusionMode[] = ["rrf", "weighted"];

type AppRetrievalOverride = {
  method?: RetrievalMethod;
  fusion_mode?: FusionMode;
  vector_weight?: number;
  rerank_enabled?: boolean;
  rerank_provider?: string | null;
  rerank_model?: string | null;
  retrieval_mode?: RetrievalMode;
  query_rewrite_enabled?: boolean;
};

function readAppKnowledge(
  form: FormData,
  current: AppKnowledgeBody,
  extraBaseId?: string,
  override?: AppRetrievalOverride,
): AppKnowledgeBody {
  const fallback = current.retrieval;
  const threshold = formText(form, "score_threshold").trim();
  const ids = form.getAll("knowledge_base_ids").map(String);
  if (extraBaseId && !ids.includes(extraBaseId)) ids.push(extraBaseId);
  const mode = (override?.retrieval_mode ??
    (formText(form, "retrieval_mode") || "automatic")) as RetrievalMode;
  const method = (override?.method ??
    (formText(form, "method") || fallback?.method || "hybrid")) as RetrievalMethod;
  const rawFusion = formText(form, "fusion_mode");
  const rawWeight = formText(form, "vector_weight").trim();
  return {
    knowledge_base_ids: ids,
    // A base that is no longer linked takes its conditions with it.
    filters: (current.filters ?? []).filter((filter) => ids.includes(filter.knowledge_base_id)),
    retrieval: {
      method,
      fusion_mode: (override?.fusion_mode ??
        (rawFusion || fallback?.fusion_mode || "rrf")) as FusionMode,
      vector_weight:
        override?.vector_weight ??
        (rawWeight ? Number(rawWeight) : (fallback?.vector_weight ?? 0.7)),
      top_k: Number(formText(form, "top_k")),
      score_threshold: threshold ? Number(threshold) : null,
      rerank_enabled: override?.rerank_enabled ?? formChecked(form, "rerank_enabled"),
      rerank_provider:
        override && "rerank_provider" in override
          ? override.rerank_provider
          : formOptionalText(form, "rerank_provider"),
      rerank_model:
        override && "rerank_model" in override
          ? override.rerank_model
          : formOptionalText(form, "rerank_model"),
      show_sources: formChecked(form, "show_sources"),
      retrieval_mode: mode,
      query_rewrite_enabled:
        override?.query_rewrite_enabled ??
        (mode === "automatic" ? formChecked(form, "query_rewrite_enabled") : true),
    },
  };
}

function sameAppKnowledge(a: AppKnowledgeBody, b: AppKnowledgeBody): boolean {
  const idsA = [...(a.knowledge_base_ids ?? [])].toSorted();
  const idsB = [...(b.knowledge_base_ids ?? [])].toSorted();
  if (idsA.length !== idsB.length || idsA.some((id, idx) => id !== idsB[idx])) return false;
  if (!sameFilters(a.filters, b.filters)) return false;
  return (
    (a.retrieval?.method ?? "hybrid") === (b.retrieval?.method ?? "hybrid") &&
    (a.retrieval?.fusion_mode ?? "rrf") === (b.retrieval?.fusion_mode ?? "rrf") &&
    (a.retrieval?.vector_weight ?? 0.7) === (b.retrieval?.vector_weight ?? 0.7) &&
    (a.retrieval?.top_k ?? 4) === (b.retrieval?.top_k ?? 4) &&
    (a.retrieval?.score_threshold ?? null) === (b.retrieval?.score_threshold ?? null) &&
    (a.retrieval?.rerank_enabled ?? false) === (b.retrieval?.rerank_enabled ?? false) &&
    (a.retrieval?.rerank_provider ?? null) === (b.retrieval?.rerank_provider ?? null) &&
    (a.retrieval?.rerank_model ?? null) === (b.retrieval?.rerank_model ?? null) &&
    (a.retrieval?.show_sources ?? true) === (b.retrieval?.show_sources ?? true) &&
    (a.retrieval?.retrieval_mode ?? "automatic") === (b.retrieval?.retrieval_mode ?? "automatic") &&
    (a.retrieval?.query_rewrite_enabled ?? true) === (b.retrieval?.query_rewrite_enabled ?? true)
  );
}

/**
 * Which knowledge bases the app answers from, and how their results are merged. Changes save
 * automatically when checkboxes are toggled or numeric inputs lose focus.
 */
export function AppKnowledgePanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const current = useAppKnowledge(appId);
  const indicator = useSaveIndicator();

  return (
    <>
      <PageHeader title={t("knowledge.app.title")} description={t("knowledge.app.hint")} />
      <Panel
        saveState={indicator.status}
        savingLabel={t("common.saving")}
        savedLabel={t("common.saved")}
      >
        <FormError>{current.isError ? errorText(current.error) : null}</FormError>
        {!current.data && !current.isError ? (
          <SkeletonLines rows={3} label={t("common.loading")} />
        ) : null}
        {current.data ? (
          <AppKnowledgeForm appId={appId} current={current.data} indicator={indicator} />
        ) : null}
      </Panel>
    </>
  );
}

function AppKnowledgeForm({
  appId,
  current,
  indicator,
}: {
  appId: string;
  current: AppKnowledgeBody;
  indicator: ReturnType<typeof useSaveIndicator>;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const save = useSetAppKnowledge();
  const formRef = useRef<HTMLFormElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const linked = new Set(current.knowledge_base_ids);
  const retrieval = current.retrieval;
  const savedMode: RetrievalMode = retrieval?.retrieval_mode ?? "automatic";
  const [retrievalMode, setRetrievalMode] = useState<RetrievalMode>(savedMode);
  const [prevMode, setPrevMode] = useState<RetrievalMode>(savedMode);
  const savedMethod: RetrievalMethod = retrieval?.method ?? "hybrid";
  const [method, setMethod] = useState<RetrievalMethod>(savedMethod);
  const [prevMethod, setPrevMethod] = useState<RetrievalMethod>(savedMethod);

  if (prevMode !== savedMode) {
    setPrevMode(savedMode);
    setRetrievalMode(savedMode);
  }
  if (prevMethod !== savedMethod) {
    setPrevMethod(savedMethod);
    setMethod(savedMethod);
  }

  useEffect(
    () => () => {
      if (debounceRef.current !== null) clearTimeout(debounceRef.current);
    },
    [],
  );

  function commit(extraBaseId?: string, override?: AppRetrievalOverride) {
    if (debounceRef.current !== null) {
      clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    const formEl = formRef.current;
    if (!formEl) return;
    if (!formEl.checkValidity()) {
      formEl.reportValidity();
      return;
    }
    const body = readAppKnowledge(new FormData(formEl), current, extraBaseId, override);
    if (sameAppKnowledge(body, current)) return;
    indicator.markSaving();
    save.mutate(
      { path: { app_id: appId }, body },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
  }

  /** Conditions save from their own dialog, on top of what is already saved. */
  function saveConditions(kbId: string, conditions: PropertyConditionBody[], close: () => void) {
    const others = (current.filters ?? []).filter((filter) => filter.knowledge_base_id !== kbId);
    const body: AppKnowledgeBody = {
      ...current,
      filters: conditions.length ? [...others, { knowledge_base_id: kbId, conditions }] : others,
    };
    if (sameFilters(body.filters, current.filters)) {
      close();
      return;
    }
    save.mutate({ path: { app_id: appId }, body }, { onSuccess: close });
  }

  function scheduleCommit() {
    if (debounceRef.current !== null) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      debounceRef.current = null;
      commit();
    }, CHECKBOX_DEBOUNCE_MS);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    commit();
  }

  return (
    <form ref={formRef} onSubmit={submit} className="flex flex-col gap-5">
      <BaseChoices
        linked={linked}
        onToggle={scheduleCommit}
        onQuickCreated={(kbId) => commit(kbId)}
        conditions={{
          filters: current.filters ?? [],
          error: save.isError ? errorText(save.error) : null,
          pending: save.isPending,
          reset: save.reset,
          save: saveConditions,
        }}
      />
      <div className="flex flex-col gap-4 border-t border-border pt-5">
        <div className="max-w-md">
          <SelectField
            name="retrieval_mode"
            label={t("knowledge.app.retrievalMode")}
            description={t("knowledge.app.retrievalModeHint")}
            value={retrievalMode}
            onValueChange={(next) => {
              const mode = next as RetrievalMode;
              setRetrievalMode(mode);
              commit(undefined, { retrieval_mode: mode });
            }}
            options={[
              { value: "automatic", label: t("knowledge.app.retrievalModes.automatic") },
              { value: "agent_driven", label: t("knowledge.app.retrievalModes.agent_driven") },
            ]}
          />
        </div>
        {retrievalMode === "automatic" ? (
          <div className="flex flex-col gap-1">
            <CheckboxField
              name="query_rewrite_enabled"
              label={t("knowledge.app.queryRewrite")}
              defaultChecked={retrieval?.query_rewrite_enabled ?? true}
              onCheckedChange={scheduleCommit}
            />
            <p className="pl-6 text-xs text-muted">{t("knowledge.app.queryRewriteHint")}</p>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-border bg-background/60 px-3 py-2 text-xs text-muted">
            <span>{t("knowledge.app.agentDrivenToolsHint")}</span>
            <Link
              href={`/agents/${appId}/tools`}
              className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
            >
              {t("knowledge.app.openTools")}
              <ArrowRight size={12} aria-hidden="true" />
            </Link>
          </div>
        )}
        <div className="@container max-w-3xl">
          <div className="grid gap-4 @lg:grid-cols-2 @3xl:grid-cols-3">
            <SelectField
              name="method"
              label={t("knowledge.method")}
              value={method}
              onValueChange={(next) => {
                const nextMethod = next as RetrievalMethod;
                setMethod(nextMethod);
                commit(undefined, { method: nextMethod });
              }}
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
                  defaultValue={retrieval?.fusion_mode ?? "rrf"}
                  onValueChange={(next) => commit(undefined, { fusion_mode: next as FusionMode })}
                  options={FUSION_MODES.map((fusion) => ({
                    value: fusion,
                    label: t(`knowledge.fusionModes.${fusion}`),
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
                    className="w-28"
                    defaultValue={retrieval?.vector_weight ?? 0.7}
                    onBlur={() => commit()}
                  />
                </Field>
              </>
            ) : null}
          </div>
        </div>
        <div className="grid max-w-md gap-4 sm:grid-cols-2">
          <Field label={t("knowledge.topK")} description={t("knowledge.app.topKHint")}>
            <FieldControl
              name="top_k"
              type="number"
              required
              min={1}
              max={20}
              className="w-28"
              defaultValue={retrieval?.top_k ?? 4}
              onBlur={() => commit()}
            />
          </Field>
          <Field
            label={t("knowledge.scoreThreshold")}
            description={t("knowledge.scoreThresholdHint")}
          >
            <FieldControl
              name="score_threshold"
              type="number"
              min={0}
              max={1}
              step={0.05}
              className="w-28"
              defaultValue={retrieval?.score_threshold ?? undefined}
              onBlur={() => commit()}
            />
          </Field>
        </div>
        <RerankFields
          enabled={retrieval?.rerank_enabled ?? false}
          provider={retrieval?.rerank_provider}
          model={retrieval?.rerank_model}
          onCommit={(patch) => commit(undefined, patch)}
        />
        <CheckboxField
          name="show_sources"
          label={t("knowledge.app.showSources")}
          defaultChecked={retrieval?.show_sources ?? true}
          onCheckedChange={scheduleCommit}
        />
      </div>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
    </form>
  );
}

type ConditionsState = {
  filters: readonly AppKnowledgeFilterBody[];
  error: string | null;
  pending: boolean;
  reset: () => void;
  save: (kbId: string, conditions: PropertyConditionBody[], close: () => void) => void;
};

/** A checkbox per knowledge base of the workspace; quick-created bases link immediately. */
function BaseChoices({
  linked,
  onToggle,
  onQuickCreated,
  conditions,
}: {
  linked: ReadonlySet<string>;
  onToggle: () => void;
  onQuickCreated: (kbId: string) => void;
  conditions: ConditionsState;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const bases = useKnowledgeBases();
  const [createdIds, setCreatedIds] = useState<ReadonlySet<string>>(new Set());
  const labelId = useId();

  function handleCreated(kbId: string) {
    setCreatedIds((prev) => new Set(prev).add(kbId));
    onQuickCreated(kbId);
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-3">
        <span id={labelId} className="text-base font-semibold">
          {t("knowledge.app.bases")}
        </span>
        {bases.data?.length ? (
          <CreateKnowledgeBaseDialog onCreated={(kb) => handleCreated(kb.id)} />
        ) : null}
      </div>
      <fieldset aria-labelledby={labelId} className="flex flex-col gap-2">
        <FormError>{bases.isError ? errorText(bases.error) : null}</FormError>
        {!bases.data && !bases.isError ? (
          <SkeletonLines rows={2} label={t("common.loading")} />
        ) : null}
        {bases.data?.length === 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-dashed border-border p-3">
            <p className="text-sm text-muted">{t("knowledge.app.noBases")}</p>
            <CreateKnowledgeBaseDialog onCreated={(kb) => handleCreated(kb.id)} />
          </div>
        ) : null}
        {bases.data?.map((kb) => (
          <div
            key={kb.id}
            className="flex items-center justify-between gap-3 rounded-control border border-border/60 bg-background/40 px-3 py-2"
          >
            <CheckboxField
              name="knowledge_base_ids"
              value={kb.id}
              label={
                <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5">
                  <span className="font-medium text-foreground">{kb.name}</span>
                  <span className="text-xs text-muted">
                    {t(`knowledge.searchModes.${kb.search_mode}`)}
                  </span>
                  <span
                    className={cx(
                      "text-xs tabular-nums",
                      kb.document_count === 0 ? "text-warning" : "text-muted",
                    )}
                  >
                    · {t("knowledge.app.docCount", { count: kb.document_count })}
                  </span>
                </span>
              }
              defaultChecked={linked.has(kb.id) || createdIds.has(kb.id)}
              onCheckedChange={onToggle}
            />
            <div className="flex shrink-0 items-center gap-2">
              {linked.has(kb.id) && kb.property_fields.length > 0 ? (
                <ConditionsDialog
                  kb={kb}
                  conditions={
                    conditions.filters.find((f) => f.knowledge_base_id === kb.id)?.conditions ?? []
                  }
                  error={conditions.error}
                  pending={conditions.pending}
                  onOpen={conditions.reset}
                  onSave={(next, close) => conditions.save(kb.id, next, close)}
                />
              ) : null}
              <Link
                href={ROUTES.knowledgeBase(kb.id)}
                className="group/open inline-flex shrink-0 items-center gap-1 rounded-control px-2 py-1 text-xs font-medium text-primary transition-colors hover:bg-primary/10"
              >
                {t("knowledge.app.openBase")}
                <ArrowRight
                  size={12}
                  aria-hidden="true"
                  className="transition-transform duration-150 group-hover/open:translate-x-0.5 motion-reduce:transition-none"
                />
              </Link>
            </div>
          </div>
        ))}
      </fieldset>
    </div>
  );
}
