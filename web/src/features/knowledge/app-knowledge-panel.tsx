"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { type AppKnowledgeBody, useApiErrorText } from "@/shared/api";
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
  SkeletonLines,
  useSaveIndicator,
} from "@/shared/ui";

import { CreateKnowledgeBaseDialog } from "./create-knowledge-base-dialog";
import { CHECKBOX_DEBOUNCE_MS } from "./knowledge-constants";
import { useAppKnowledge, useKnowledgeBases, useSetAppKnowledge } from "./knowledge-queries";
import { RerankFields } from "./source-fields";

function readAppKnowledge(
  form: FormData,
  extraBaseId?: string,
  rerankOverride?: {
    rerank_enabled: boolean;
    rerank_provider: string | null;
    rerank_model: string | null;
  },
): AppKnowledgeBody {
  const threshold = formText(form, "score_threshold").trim();
  const ids = form.getAll("knowledge_base_ids").map(String);
  if (extraBaseId && !ids.includes(extraBaseId)) ids.push(extraBaseId);
  return {
    knowledge_base_ids: ids,
    retrieval: {
      top_k: Number(formText(form, "top_k")),
      score_threshold: threshold ? Number(threshold) : null,
      rerank_enabled: rerankOverride?.rerank_enabled ?? formChecked(form, "rerank_enabled"),
      rerank_provider:
        rerankOverride !== undefined
          ? rerankOverride.rerank_provider
          : formOptionalText(form, "rerank_provider"),
      rerank_model:
        rerankOverride !== undefined
          ? rerankOverride.rerank_model
          : formOptionalText(form, "rerank_model"),
      show_sources: formChecked(form, "show_sources"),
    },
  };
}

function sameAppKnowledge(a: AppKnowledgeBody, b: AppKnowledgeBody): boolean {
  const idsA = [...(a.knowledge_base_ids ?? [])].toSorted();
  const idsB = [...(b.knowledge_base_ids ?? [])].toSorted();
  if (idsA.length !== idsB.length || idsA.some((id, idx) => id !== idsB[idx])) return false;
  return (
    (a.retrieval?.top_k ?? 4) === (b.retrieval?.top_k ?? 4) &&
    (a.retrieval?.score_threshold ?? null) === (b.retrieval?.score_threshold ?? null) &&
    (a.retrieval?.rerank_enabled ?? false) === (b.retrieval?.rerank_enabled ?? false) &&
    (a.retrieval?.rerank_provider ?? null) === (b.retrieval?.rerank_provider ?? null) &&
    (a.retrieval?.rerank_model ?? null) === (b.retrieval?.rerank_model ?? null) &&
    (a.retrieval?.show_sources ?? true) === (b.retrieval?.show_sources ?? true)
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

  useEffect(
    () => () => {
      if (debounceRef.current !== null) clearTimeout(debounceRef.current);
    },
    [],
  );

  function commit(
    extraBaseId?: string,
    rerankOverride?: {
      rerank_enabled: boolean;
      rerank_provider: string | null;
      rerank_model: string | null;
    },
  ) {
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
    const body = readAppKnowledge(new FormData(formEl), extraBaseId, rerankOverride);
    if (sameAppKnowledge(body, current)) return;
    indicator.markSaving();
    save.mutate(
      { path: { app_id: appId }, body },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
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
      />
      <div className="flex flex-col gap-4 border-t border-border pt-5">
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

/** A checkbox per knowledge base of the workspace; quick-created bases link immediately. */
function BaseChoices({
  linked,
  onToggle,
  onQuickCreated,
}: {
  linked: ReadonlySet<string>;
  onToggle: () => void;
  onQuickCreated: (kbId: string) => void;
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
        ))}
      </fieldset>
    </div>
  );
}
