"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type AppKnowledgeBody,
  listRolesOptions,
  type RoleResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  formChecked,
  formText,
  Panel,
  SkeletonLines,
  useSaveIndicator,
} from "@/shared/ui";

import { CreateKnowledgeBaseDialog } from "./create-knowledge-base-dialog";
import { useAppKnowledge, useKnowledgeBases, useSetAppKnowledge } from "./knowledge-queries";

const CHECKBOX_DEBOUNCE_MS = 250;

function readAppKnowledge(form: FormData, extraBaseId?: string): AppKnowledgeBody {
  const threshold = formText(form, "score_threshold").trim();
  const ids = form.getAll("knowledge_base_ids").map(String);
  if (extraBaseId && !ids.includes(extraBaseId)) ids.push(extraBaseId);
  return {
    knowledge_base_ids: ids,
    retrieval: {
      top_k: Number(formText(form, "top_k")),
      score_threshold: threshold ? Number(threshold) : null,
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
    <Panel
      title={t("knowledge.app.title")}
      description={t("knowledge.app.hint")}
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

  function commit(extraBaseId?: string) {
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
    const body = readAppKnowledge(new FormData(formEl), extraBaseId);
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
    <form ref={formRef} onSubmit={submit} className="flex flex-col gap-4">
      <BaseChoices
        appId={appId}
        linked={linked}
        onToggle={scheduleCommit}
        onQuickCreated={(kbId) => commit(kbId)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("knowledge.topK")} description={t("knowledge.app.topKHint")}>
          <FieldControl
            name="top_k"
            type="number"
            required
            min={1}
            max={20}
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
            defaultValue={retrieval?.score_threshold ?? undefined}
            onBlur={() => commit()}
          />
        </Field>
      </div>
      <CheckboxField
        name="show_sources"
        label={t("knowledge.app.showSources")}
        defaultChecked={retrieval?.show_sources ?? true}
        onCheckedChange={scheduleCommit}
      />
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
    </form>
  );
}

/** A checkbox per knowledge base of the workspace; quick-created bases link immediately. */
function BaseChoices({
  appId,
  linked,
  onToggle,
  onQuickCreated,
}: {
  appId: string;
  linked: ReadonlySet<string>;
  onToggle: () => void;
  onQuickCreated: (kbId: string) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const bases = useKnowledgeBases();
  const appRoles = useQuery(listRolesOptions({ path: { app_id: appId } }));
  const [createdIds, setCreatedIds] = useState<ReadonlySet<string>>(new Set());
  const labelId = useId();

  function handleCreated(kbId: string) {
    setCreatedIds((prev) => new Set(prev).add(kbId));
    onQuickCreated(kbId);
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="mb-1 flex min-h-9 items-center justify-between gap-3">
        <span id={labelId} className="text-sm font-medium">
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
          <div key={kb.id} className="flex flex-col gap-0.5">
            <CheckboxField
              name="knowledge_base_ids"
              value={kb.id}
              label={`${kb.name} · ${t(`knowledge.searchModes.${kb.search_mode}`)}`}
              defaultChecked={linked.has(kb.id) || createdIds.has(kb.id)}
              onCheckedChange={onToggle}
            />
            {linked.has(kb.id) && appRoles.data ? (
              <Readers kbId={kb.id} roleIds={kb.role_ids} appRoles={appRoles.data} />
            ) : null}
          </div>
        ))}
      </fieldset>
    </div>
  );
}

/** Which roles of this app can read a linked knowledge base (spec P2-08 example 13). */
function Readers({
  kbId,
  roleIds,
  appRoles,
}: {
  kbId: string;
  roleIds: readonly string[];
  appRoles: readonly RoleResponse[];
}) {
  const { t } = useTranslation();
  const readers = appRoles.filter((role) => roleIds.includes(role.id)).map((role) => role.name);
  if (readers.length) {
    return (
      <p className="pl-7 text-xs text-muted">
        {t("knowledge.app.readableBy", { roles: readers.join(", ") })}
      </p>
    );
  }
  return (
    <p role="status" className="pl-7 text-xs text-warning">
      {t("knowledge.app.noReader")}{" "}
      <Link
        href={`/knowledge/${kbId}/settings`}
        className="font-medium text-primary hover:underline"
      >
        {t("knowledge.app.grantAccess")}
      </Link>
    </p>
  );
}
